"""SQLite storage: one file, one connection per request.

Schema changes are numbered migrations tracked in PRAGMA user_version, so startup upgrades an
existing database in place. Add a migration by appending to MIGRATIONS; never edit a shipped one.

Times are stored as UTC text, "2027-03-24T07:05:00Z" (second precision), which sorts correctly as
text, so range queries are plain string comparisons.
"""
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

MIGRATIONS = [
    # 1: accounts, sessions, events, household settings
    """
    CREATE TABLE users (
        id            INTEGER PRIMARY KEY,
        username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
        display_name  TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        created_at    TEXT NOT NULL
    );
    CREATE TABLE sessions (
        token_hash   TEXT PRIMARY KEY,  -- sha256 of the cookie value; the value itself is not stored
        user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        created_at   TEXT NOT NULL,
        last_seen_at TEXT NOT NULL,
        user_agent   TEXT
    );
    CREATE TABLE events (
        id         TEXT PRIMARY KEY,    -- UUID chosen by the phone, so a retried save is harmless
        kind       TEXT NOT NULL,       -- feed | sleep | diaper
        start_at   TEXT NOT NULL,
        end_at     TEXT,                -- = start_at for instant events; NULL while a timer runs
        details    TEXT NOT NULL DEFAULT '{}',  -- JSON; its shape depends on kind (app/events.py)
        note       TEXT,
        created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
        created_at TEXT NOT NULL,
        updated_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
        updated_at TEXT NOT NULL
    );
    CREATE INDEX events_start_at ON events(start_at);
    CREATE TABLE settings (
        key   TEXT PRIMARY KEY,
        value TEXT NOT NULL             -- JSON
    );
    """,
    # 2: two-step sign-in. Every account needs an authenticator secret before it can sign in.
    """
    ALTER TABLE users ADD COLUMN totp_secret TEXT;
    ALTER TABLE users ADD COLUMN totp_last_step INTEGER;  -- the newest code accepted; older ones are refused
    """,
    # 3: the app no longer keeps the baby's name or birth date
    """
    DELETE FROM settings WHERE key = 'baby';
    """,
]


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def to_text(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def from_text(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def connect(path: Path) -> sqlite3.Connection:
    # FastAPI may run one request's dependencies on different worker threads, one after another.
    # Each connection belongs to one request and is never used by two threads at once, so
    # sqlite3's same-thread check only gets in the way.
    conn = sqlite3.connect(path, timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init(path: Path) -> None:
    """Create the database if needed and apply any migrations it has not had yet."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path)
    try:
        # WAL lets the app read while the CLI or a backup writes; the setting stays with the file
        conn.execute("PRAGMA journal_mode = WAL")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        for number, sql in enumerate(MIGRATIONS[version:], start=version + 1):
            conn.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;")
    finally:
        conn.close()
