"""Limits on guessing, kept in the database so a restart forgets nothing.

Every failed sign-in is recorded twice: against the address it came from and against the username
it named. Either key is refused for a while once it has too many recent failures:

    10 in any 15 minutes   (a burst)
    30 in any 24 hours     (a slow, steady attempt)

Separately, an account whose password was right but whose code was wrong CODE_STRIKES times in a
row is locked for LOCK_HOURS: that pattern means someone else knows the password. The lock covers
password sign-in only, so the owner can still get in with a passkey, and the parents get an alert.
"""
import time
from datetime import timedelta

from app import db

LIMITS = ((10, 15 * 60), (30, 24 * 3600))
KEEP = max(window for _, window in LIMITS)
CODE_STRIKES = 3
LOCK_HOURS = 24


def retry_after(conn, key: str, now: float | None = None) -> int:
    """Seconds until `key` may try again; 0 if it may try now."""
    now = time.time() if now is None else now
    wait = 0
    for limit, window in LIMITS:
        rows = conn.execute(
            "SELECT at FROM login_failures WHERE key = ? AND at > ? ORDER BY at DESC LIMIT ?",
            (key, now - window, limit),
        ).fetchall()
        if len(rows) >= limit:
            # free again when the oldest of the last `limit` failures leaves the window
            wait = max(wait, int(rows[-1]["at"] + window - now) + 1)
    return wait


def fail(conn, key: str, now: float | None = None) -> bool:
    """Record a failure. True when this one reaches the daily limit (worth an alert, once)."""
    now = time.time() if now is None else now
    with conn:
        conn.execute("DELETE FROM login_failures WHERE at < ?", (now - KEEP,))
        conn.execute("INSERT INTO login_failures (key, at) VALUES (?, ?)", (key, now))
        count = conn.execute("SELECT COUNT(*) FROM login_failures WHERE key = ? AND at > ?", (key, now - KEEP)).fetchone()[0]
    daily = LIMITS[-1][0]
    return count == daily


def clear(conn, key: str) -> None:
    with conn:
        conn.execute("DELETE FROM login_failures WHERE key = ?", (key,))


def locked_until(row) -> str | None:
    """The lock's end (UTC text) if the account is locked now, else None."""
    until = row["locked_until"]
    if until and db.from_text(until) > db.utc_now():
        return until
    return None


def code_strike(conn, user_id: int) -> str | None:
    """Count a right-password-wrong-code failure; locks the account on the last strike.
    Returns the lock's end when this strike locked it."""
    with conn:
        strikes = conn.execute(
            "UPDATE users SET code_failures = code_failures + 1 WHERE id = ? RETURNING code_failures", (user_id,)
        ).fetchone()[0]
        if strikes < CODE_STRIKES:
            return None
        until = db.to_text(db.utc_now() + timedelta(hours=LOCK_HOURS))
        conn.execute("UPDATE users SET code_failures = 0, locked_until = ? WHERE id = ?", (until, user_id))
        return until


def signed_in(conn, user_id: int) -> None:
    with conn:
        conn.execute("UPDATE users SET code_failures = 0 WHERE id = ?", (user_id,))


def unlock(conn, user_id: int) -> None:
    with conn:
        conn.execute("UPDATE users SET code_failures = 0, locked_until = NULL WHERE id = ?", (user_id,))
