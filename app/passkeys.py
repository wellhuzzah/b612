"""Passkeys: sign in with Face ID, Touch ID, a fingerprint or a password manager (iCloud Keychain,
Google Password Manager, Bitwarden, 1Password...), instead of the password and code.

A passkey is a key pair made on the phone or in the password manager for this site only. The
server keeps the public half; signing in, the phone proves it holds the private half by signing a
one-time challenge, after Face ID or similar. Nothing secret is stored here, a passkey only ever
works on https://b612.letsfriggen.party (the browser enforces that), and it can't be phished.

Adding one needs a signed-in phone *and* the account's current 6-digit code, so a stolen session
alone can't plant a passkey. Every add and removal sends an alert.
"""
import json
import logging
import secrets
import threading
import time

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from pydantic import BaseModel, Field, field_validator
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from app import db, guard, notify, security
from app.auth import client_ip, device_name, refuse_if_throttled, start_session
from app.deps import current_user, get_db

log = logging.getLogger("babylog")
router = APIRouter(prefix="/auth/passkeys", tags=["passkeys"])

REFUSED = "That passkey wasn't accepted."
EXPIRED = "That took too long. Try again."
FLOW_SECONDS = 300
MAX_CREDENTIAL_JSON = 32_000

# Where a passkey is kept, from the "AAGUID" its maker reports (a public, per-product id)
KEPT_IN = {
    "fbfc3007-154e-4ecc-8c0b-6e020557d7bd": "iCloud Keychain",
    "dd4ec289-e01d-41c9-bb89-70fa845d4bf2": "iCloud Keychain",
    "ea9b8d66-4d01-1d21-3ce4-b6b48cb575d4": "Google Password Manager",
    "d548826e-79b4-db40-a3d8-11116f7e8349": "Bitwarden",
    "bada5566-a7aa-401f-bd96-45619a55120d": "1Password",
    "08987058-cadc-4b81-b6e1-30de50dcbe96": "Windows Hello",
    "9ddd1817-af5a-4672-a2b9-3e3dd95000a9": "Windows Hello",
    "6028b017-b1d4-4c02-b4b3-afcdafc96bb2": "Windows Hello",
}


class Flows:
    """Challenges handed out and not yet answered: single use, five minutes. One process, so memory."""

    def __init__(self):
        self._open: dict[str, tuple[str, bytes, int | None, float]] = {}
        self._lock = threading.Lock()

    def put(self, kind: str, challenge: bytes, user_id: int | None) -> str:
        flow = secrets.token_urlsafe(24)
        now = time.monotonic()
        with self._lock:
            for key in [k for k, v in self._open.items() if v[3] < now]:
                del self._open[key]
            if len(self._open) > 1000:  # a flood of unanswered requests: drop the oldest
                for key in sorted(self._open, key=lambda k: self._open[k][3])[:500]:
                    del self._open[key]
            self._open[flow] = (kind, challenge, user_id, now + FLOW_SECONDS)
        return flow

    def take(self, flow: str, kind: str) -> tuple[bytes, int | None] | None:
        with self._lock:
            found = self._open.pop(flow, None)
        if found is None or found[0] != kind or found[3] < time.monotonic():
            return None
        return found[1], found[2]


class CodeIn(BaseModel):
    code: str = Field(min_length=1, max_length=12)


class CredentialIn(BaseModel):
    flow: str = Field(min_length=10, max_length=100)
    credential: dict

    @field_validator("credential")
    @classmethod
    def small(cls, v):
        if len(json.dumps(v)) > MAX_CREDENTIAL_JSON:
            raise ValueError("too large")
        return v


def _flows(request: Request) -> Flows:
    return request.app.state.passkey_flows


def _listing(row) -> dict:
    return {"id": row["id"], "name": row["name"], "account": row["display_name"], "created_at": row["created_at"], "last_used_at": row["last_used_at"]}


# --- adding one (signed in) ------------------------------------------------------------------


@router.post("/register/options")
def register_options(body: CodeIn, request: Request, user=Depends(current_user), conn=Depends(get_db)):
    settings = request.app.state.settings
    user_key = "user:" + user["username"].lower()
    refuse_if_throttled(conn, user_key)
    row = conn.execute("SELECT totp_secret, totp_last_step, passkey_handle FROM users WHERE id = ?", (user["id"],)).fetchone()
    step = security.totp_match(row["totp_secret"], body.code, row["totp_last_step"]) if row["totp_secret"] else None
    with conn:
        claimed = step is not None and conn.execute(
            "UPDATE users SET totp_last_step = ? WHERE id = ? AND (totp_last_step IS NULL OR totp_last_step < ?)",
            (step, user["id"], step),
        ).rowcount
    if not claimed:
        guard.fail(conn, user_key)
        log.warning("%s: wrong code when adding a passkey, from %s", user["username"], client_ip(request))
        raise HTTPException(401, "That code doesn't match. Use the current one from your authenticator app.")

    handle = row["passkey_handle"]
    if handle is None:
        handle = bytes_to_base64url(secrets.token_bytes(16))
        with conn:
            conn.execute("UPDATE users SET passkey_handle = ? WHERE id = ?", (handle, user["id"]))
    existing = conn.execute("SELECT id FROM passkeys WHERE user_id = ?", (user["id"],)).fetchall()
    options = generate_registration_options(
        rp_id=settings.rp_id,
        rp_name="B-612",
        user_id=base64url_to_bytes(handle),
        user_name=user["username"],
        user_display_name=user["name"],
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED,  # stored on the phone, so no username is needed later
            user_verification=UserVerificationRequirement.REQUIRED,  # Face ID, fingerprint or the phone's passcode
        ),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(r["id"])) for r in existing],
    )
    flow = _flows(request).put("register", options.challenge, user["id"])
    return {"flow": flow, "options": json.loads(options_to_json(options))}


@router.post("/register")
def register(body: CredentialIn, request: Request, user=Depends(current_user), conn=Depends(get_db)):
    settings = request.app.state.settings
    got = _flows(request).take(body.flow, "register")
    if got is None or got[1] != user["id"]:
        raise HTTPException(400, EXPIRED)
    try:
        v = verify_registration_response(
            credential=body.credential,
            expected_challenge=got[0],
            expected_rp_id=settings.rp_id,
            expected_origin=settings.origin,
            require_user_verification=True,
        )
    except Exception as e:  # noqa: BLE001 - any failure to verify is the same answer
        log.warning("%s: passkey not added (%s: %s)", user["username"], type(e).__name__, str(e)[:200])
        raise HTTPException(400, "This phone's passkey couldn't be checked, so it wasn't added.") from None
    name = KEPT_IN.get(str(v.aaguid)) or device_name(request.headers.get("user-agent") or "")
    passkey_id = bytes_to_base64url(v.credential_id)
    now = db.to_text(db.utc_now())
    with conn:
        conn.execute(
            "INSERT INTO passkeys (id, user_id, public_key, sign_count, name, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (passkey_id, user["id"], v.credential_public_key, v.sign_count, name, now),
        )
    log.info("%s added a passkey (%s) from %s", user["username"], name, client_ip(request))
    notify.send(settings, f"{user['name']} added a passkey", f"A passkey in {name} can now sign in to {user['username']}. "
                "If this wasn't you, remove it in Settings or with admin.cmd.", tags="key")
    row = conn.execute("SELECT p.*, u.display_name FROM passkeys p JOIN users u ON u.id = p.user_id WHERE p.id = ?", (passkey_id,)).fetchone()
    return _listing(row)


# --- the list (signed in) --------------------------------------------------------------------


@router.get("")
def list_passkeys(user=Depends(current_user), conn=Depends(get_db)):
    rows = conn.execute(
        "SELECT p.*, u.display_name FROM passkeys p JOIN users u ON u.id = p.user_id ORDER BY u.id, p.created_at"
    ).fetchall()
    return {"passkeys": [_listing(r) for r in rows]}


@router.delete("/{passkey_id}", status_code=204)
def remove_passkey(
    request: Request,
    passkey_id: str = Path(pattern=r"^[A-Za-z0-9_-]{1,1400}$"),
    user=Depends(current_user),
    conn=Depends(get_db),
):
    row = conn.execute("SELECT p.name, u.display_name FROM passkeys p JOIN users u ON u.id = p.user_id WHERE p.id = ?", (passkey_id,)).fetchone()
    with conn:
        conn.execute("DELETE FROM passkeys WHERE id = ?", (passkey_id,))
    if row:
        log.info("%s removed %s's passkey (%s)", user["username"], row["display_name"], row["name"])
        notify.send(request.app.state.settings, "Passkey removed", f"{user['name']} removed {row['display_name']}'s passkey in {row['name']}.", tags="key")


# --- signing in with one ----------------------------------------------------------------------


@router.post("/login/options")
def login_options(request: Request, conn=Depends(get_db)):
    refuse_if_throttled(conn, "ip:" + client_ip(request))
    settings = request.app.state.settings
    options = generate_authentication_options(rp_id=settings.rp_id, user_verification=UserVerificationRequirement.REQUIRED)
    flow = _flows(request).put("login", options.challenge, None)
    return {"flow": flow, "options": json.loads(options_to_json(options))}


@router.post("/login")
def login(body: CredentialIn, request: Request, response: Response, conn=Depends(get_db)):
    settings = request.app.state.settings
    ip = client_ip(request)
    ip_key = "ip:" + ip
    refuse_if_throttled(conn, ip_key)

    def refuse(reason: str):
        guard.fail(conn, ip_key)
        log.warning("failed passkey sign-in from %s: %s", ip, reason)
        raise HTTPException(401, REFUSED)

    got = _flows(request).take(body.flow, "login")
    if got is None:
        refuse("unknown or expired challenge")
    cred_id = body.credential.get("id")
    row = conn.execute(
        """SELECT p.id AS passkey_id, p.public_key, p.sign_count, u.id, u.username, u.display_name, u.passkey_handle
           FROM passkeys p JOIN users u ON u.id = p.user_id WHERE p.id = ?""",
        (cred_id if isinstance(cred_id, str) else "",),
    ).fetchone()
    if row is None:
        refuse("unknown passkey")
    handle = (body.credential.get("response") or {}).get("userHandle")
    if handle and handle != row["passkey_handle"]:
        refuse("passkey and account don't match")
    try:
        v = verify_authentication_response(
            credential=body.credential,
            expected_challenge=got[0],
            expected_rp_id=settings.rp_id,
            expected_origin=settings.origin,
            credential_public_key=row["public_key"],
            credential_current_sign_count=row["sign_count"],
            require_user_verification=True,
        )
    except Exception as e:  # noqa: BLE001
        refuse(f"{type(e).__name__}: {str(e)[:200]}")
    with conn:
        conn.execute(
            "UPDATE passkeys SET sign_count = ?, last_used_at = ? WHERE id = ?",
            (v.new_sign_count, db.to_text(db.utc_now()), row["passkey_id"]),
        )
    return start_session(conn, request, response, row, "with a passkey")
