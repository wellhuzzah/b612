"""Sign in and out, and the list of signed-in phones.

There is no sign-up: the two accounts are made on the server with `python -m app.manage add-user`,
which also sets up two-step sign-in. Signing in takes the username, the password and the current
6-digit code from the account's authenticator app; an account without one cannot sign in at all.
"""
import logging
import secrets

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from pydantic import BaseModel, Field

from app import db, security
from app.deps import clear_session_cookie, current_user, get_db, set_session_cookie

log = logging.getLogger("babylog")
router = APIRouter(prefix="/auth", tags=["auth"])

# Failed sign-ins allowed per client address, and per username, in any 15 minutes
FAILURES_ALLOWED = 10
FAILURE_WINDOW = 15 * 60
# One message for every failure, so it never says which part was wrong
REFUSED = "That username, password and code don't match."

_dummy_hash: str | None = None


def _dummy() -> str:
    """A real hash to check against when the username doesn't exist, so the answer takes as long
    as it does for a real account and doesn't reveal which usernames exist."""
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = security.hash_password(secrets.token_hex(16))
    return _dummy_hash


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)
    code: str = Field(default="", max_length=12)


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, conn=Depends(get_db)):
    state = request.app.state
    username = body.username.strip()
    ip = request.client.host if request.client else "unknown"
    ip_key, user_key = "ip:" + ip, "user:" + username.lower()

    wait = max(state.login_throttle.retry_after(ip_key), state.login_throttle.retry_after(user_key))
    if wait:
        raise HTTPException(
            429, "Too many tries. Wait a few minutes and try again.", headers={"Retry-After": str(wait)}
        )

    row = conn.execute(
        """SELECT id, username, display_name, password_hash, totp_secret, totp_last_step
           FROM users WHERE username = ?""",
        (username,),
    ).fetchone()
    password_ok = security.verify_password(body.password, row["password_hash"] if row else _dummy())
    step = None
    if row is not None and password_ok and row["totp_secret"]:
        step = security.totp_match(row["totp_secret"], body.code, row["totp_last_step"])
    if step is None:
        state.login_throttle.fail(ip_key)
        state.login_throttle.fail(user_key)
        reason = "unknown user" if row is None else "wrong password" if not password_ok else "no two-step setup" if not row["totp_secret"] else "wrong or reused code"
        log.warning("failed sign-in for %r from %s: %s", username[:64], ip, reason)
        raise HTTPException(401, REFUSED)

    state.login_throttle.clear(user_key)
    token = security.new_token()
    now = db.to_text(db.utc_now())
    with conn:
        # the guard on the step makes a code good for one sign-in only, even if two arrive at once
        claimed = conn.execute(
            "UPDATE users SET totp_last_step = ? WHERE id = ? AND (totp_last_step IS NULL OR totp_last_step < ?)",
            (step, row["id"], step),
        ).rowcount
        if not claimed:
            raise HTTPException(401, REFUSED)
        conn.execute(
            """INSERT INTO sessions (token_hash, user_id, created_at, last_seen_at, user_agent)
               VALUES (?, ?, ?, ?, ?)""",
            (security.token_hash(token), row["id"], now, now, (request.headers.get("user-agent") or "")[:300]),
        )
    set_session_cookie(response, state.settings, token)
    log.info("%s signed in from %s (%s)", row["username"], ip, device_name(request.headers.get("user-agent") or ""))
    return {"user": {"id": row["id"], "username": row["username"], "name": row["display_name"]}}


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, user=Depends(current_user), conn=Depends(get_db)):
    with conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (request.state.session_key,))
    clear_session_cookie(response, request.app.state.settings)


@router.get("/me")
def me(user=Depends(current_user)):
    return {"user": user}


# --- signed-in phones ---------------------------------------------------------------------
# Both accounts see every session, so either parent can spot and end one they don't recognize.
# A session is named by the start of its token's hash: enough to pick it out, useless for signing in.

SESSION_ID_LEN = 16


def device_name(user_agent: str) -> str:
    for marker, name in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"),
                         ("Macintosh", "Mac"), ("Windows", "Windows"), ("CrOS", "Chromebook"), ("Linux", "Linux")):
        if marker in user_agent:
            device = name
            break
    else:
        device = "Unknown device"
    for marker, name in (("EdgA/", "Edge"), ("Edg/", "Edge"), ("CriOS", "Chrome"), ("FxiOS", "Firefox"),
                         ("SamsungBrowser", "Samsung Internet"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"),
                         ("Safari/", "Safari")):
        if marker in user_agent:
            return f"{device}, {name}"
    # iPhone home-screen apps send no "Safari/" token
    return f"{device}, home-screen app" if device in ("iPhone", "iPad") else device


@router.get("/sessions")
def list_sessions(request: Request, user=Depends(current_user), conn=Depends(get_db)):
    rows = conn.execute(
        """SELECT s.token_hash, s.created_at, s.last_seen_at, s.user_agent, u.display_name
           FROM sessions s JOIN users u ON u.id = s.user_id
           ORDER BY s.last_seen_at DESC"""
    ).fetchall()
    return {
        "sessions": [
            {
                "id": r["token_hash"][:SESSION_ID_LEN],
                "name": r["display_name"],
                "device": device_name(r["user_agent"] or ""),
                "signed_in_at": r["created_at"],
                "last_used_at": r["last_seen_at"],
                "current": r["token_hash"] == request.state.session_key,
            }
            for r in rows
        ]
    }


@router.delete("/sessions/{session_id}", status_code=204)
def end_session(
    request: Request,
    session_id: str = Path(pattern=f"^[0-9a-f]{{{SESSION_ID_LEN}}}$"),
    user=Depends(current_user),
    conn=Depends(get_db),
):
    with conn:
        ended = conn.execute("DELETE FROM sessions WHERE substr(token_hash, 1, ?) = ?", (SESSION_ID_LEN, session_id)).rowcount
    if ended:
        log.info("%s signed out session %s", user["username"], session_id)

