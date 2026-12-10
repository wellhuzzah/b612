"""Settings, read from environment variables.

The service sets them with `nssm set <service> AppEnvironmentExtra ...`. None of them is a secret,
so this project has no .env file.
"""
import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _flag(name: str, default: bool) -> bool:
    value = os.getenv(name, "").strip().lower()
    if not value:
        return default
    return value in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    db_path: Path = ROOT / "data" / "babylog.db"
    # Illustrations shown to signed-in phones (see app/art.py); not public, not in git
    art_dir: Path = ROOT / "art"
    # Folder for the automatic daily copy of the database. None turns automatic backups off.
    backup_dir: Path | None = None
    backup_keep: int = 60
    # False only for local development over plain http, where a browser drops a Secure cookie.
    cookie_secure: bool = True
    # A phone that has not opened the app for this many days has to sign in again.
    session_idle_days: int = 180
    # /docs, /redoc and /openapi.json: off unless debugging locally.
    api_docs: bool = False

    @classmethod
    def from_env(cls) -> "Settings":
        db_path = os.getenv("BABYLOG_DB", "").strip()
        backup = os.getenv("BABYLOG_BACKUP_DIR", "").strip()
        art = os.getenv("BABYLOG_ART_DIR", "").strip()
        return cls(
            db_path=Path(db_path) if db_path else cls.db_path,
            art_dir=Path(art) if art else cls.art_dir,
            backup_dir=Path(backup) if backup else None,
            backup_keep=int(os.getenv("BABYLOG_BACKUP_KEEP", "").strip() or cls.backup_keep),
            cookie_secure=_flag("BABYLOG_COOKIE_SECURE", True),
            session_idle_days=int(os.getenv("BABYLOG_SESSION_IDLE_DAYS", "").strip() or cls.session_idle_days),
            api_docs=_flag("API_DOCS", False),
        )
