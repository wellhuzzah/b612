"""Password hashing, session tokens and login throttling. Standard library only."""
import base64
import hashlib
import hmac
import secrets
import threading
import time
from collections import deque

# scrypt with one of OWASP's recommended settings (N=2^15, r=8, p=3): 32 MiB per hash
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**15, 8, 3
_MAXMEM = 64 * 1024 * 1024


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def hash_password(password: str, n: int = SCRYPT_N, r: int = SCRYPT_R, p: int = SCRYPT_P) -> str:
    """Hash for storage. The format records its own parameters, so stronger ones can come later."""
    salt = secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=_MAXMEM, dklen=32)
    return f"scrypt${n}${r}${p}${_b64(salt)}${_b64(key)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, key = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(key)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=base64.b64decode(salt),
            n=int(n),
            r=int(r),
            p=int(p),
            maxmem=_MAXMEM,
            dklen=len(expected),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


TOTP_PERIOD = 30
TOTP_ISSUER = "B-612"


def totp_new_secret() -> str:
    """A secret for an authenticator app: 160 random bits, base32 as RFC 6238 apps expect."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def totp_code(secret: str, step: int) -> str:
    """The 6-digit code for one 30-second step (RFC 6238, HMAC-SHA1, as every authenticator app does)."""
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    digest = hmac.new(key, step.to_bytes(8, "big"), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    return f"{(int.from_bytes(digest[offset:offset + 4], 'big') & 0x7FFFFFFF) % 1_000_000:06d}"


def totp_match(secret: str, code: str, last_step: int | None, now: float | None = None) -> int | None:
    """The step `code` belongs to, if it is current (one step of clock drift either way) and newer
    than the last code accepted, so a code seen over someone's shoulder can't be used again."""
    code = "".join(ch for ch in code if ch.isdigit())
    if len(code) != 6:
        return None
    current = int((time.time() if now is None else now) // TOTP_PERIOD)
    for step in (current - 1, current, current + 1):
        if (last_step is None or step > last_step) and hmac.compare_digest(totp_code(secret, step), code):
            return step
    return None


def totp_uri(secret: str, username: str) -> str:
    """What the setup QR code holds."""
    from urllib.parse import quote

    label = quote(f"{TOTP_ISSUER}:{username}")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(TOTP_ISSUER)}&algorithm=SHA1&digits=6&period={TOTP_PERIOD}"


def new_token() -> str:
    """A session cookie value: 256 random bits."""
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    """What the database keeps instead of the token, so a copy of the database can't sign anyone in."""
    return hashlib.sha256(token.encode("utf-8", "replace")).hexdigest()


class Throttle:
    """Counts failures per key over a sliding window.

    Kept in memory: the API runs as a single process, and a restart forgetting the counts is fine.
    """

    def __init__(self, limit: int, window_seconds: float):
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str, now: float) -> deque | None:
        hits = self._hits.get(key)
        if hits is None:
            return None
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        if not hits:
            del self._hits[key]
            return None
        return hits

    def retry_after(self, key: str) -> int:
        """Seconds until this key may try again; 0 if it may try now."""
        now = time.monotonic()
        with self._lock:
            hits = self._recent(key, now)
            if hits is None or len(hits) < self.limit:
                return 0
            return int(hits[0] + self.window - now) + 1

    def fail(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            if len(self._hits) > 10_000:  # many distinct keys: drop the expired ones
                for k in list(self._hits):
                    self._recent(k, now)
            self._recent(key, now)
            self._hits.setdefault(key, deque()).append(now)

    def clear(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)
