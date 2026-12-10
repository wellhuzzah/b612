"""Request dependencies: a database connection, and the signed-in user."""
from datetime import timedelta

from fastapi import Depends, HTTPException, Request, Response

from app import db, security
from app.config import Settings

# Browsers cap a cookie's lifetime at 400 days; the session is renewed while it is in use
COOKIE_MAX_AGE = 400 * 24 * 3600
# How often a session in use records that it was used (and renews its cookie)
TOUCH_EVERY = timedelta(hours=12)


def cookie_name(settings: Settings) -> str:
    # The __Host- prefix makes the browser insist on Secure, Path=/ and no Domain attribute
    return "__Host-babylog" if settings.cookie_secure else "babylog"


def set_session_cookie(response: Response, settings: Settings, token: str) -> None:
    response.set_cookie(
        cookie_name(settings),
        token,
        max_age=COOKIE_MAX_AGE,
        path="/",
        secure=settings.cookie_secure,
        httponly=True,  # page scripts can't read it
        samesite="strict",  # other sites can't make the browser send it
    )


def clear_session_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        cookie_name(settings), path="/", secure=settings.cookie_secure, httponly=True, samesite="strict"
    )


def get_db(request: Request):
    conn = db.connect(request.app.state.settings.db_path)
    try:
        yield conn
    finally:
        conn.close()


def current_user(request: Request, response: Response, conn=Depends(get_db)) -> dict:
    settings: Settings = request.app.state.settings
    token = request.cookies.get(cookie_name(settings))
    if not token:
        raise HTTPException(401, "Not signed in")
    key = security.token_hash(token)
    row = conn.execute(
        """SELECT u.id, u.username, u.display_name, s.last_seen_at
           FROM sessions s JOIN users u ON u.id = s.user_id
           WHERE s.token_hash = ?""",
        (key,),
    ).fetchone()
    if row is None:
        raise HTTPException(401, "Not signed in")

    now = db.utc_now()
    idle = now - db.from_text(row["last_seen_at"])
    if idle > timedelta(days=settings.session_idle_days):
        with conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (key,))
        raise HTTPException(401, "Signed out after a long time away")
    if idle > TOUCH_EVERY:
        with conn:
            conn.execute("UPDATE sessions SET last_seen_at = ? WHERE token_hash = ?", (db.to_text(now), key))
        set_session_cookie(response, settings, token)

    request.state.session_key = key
    return {"id": row["id"], "username": row["username"], "name": row["display_name"]}
