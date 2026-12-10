"""Settings, read from environment variables, and from the project's .env file for the one secret.

The service sets most of them with `nssm set <service> AppEnvironmentExtra ...`. The ntfy topic is
a secret (anyone who knows it can read the alerts), so it lives in .env, which only SYSTEM,
Archibald and the service can read (`python -m app.manage notify-setup` writes it). A variable set
in the environment wins over the same one in .env.
"""
import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"


def _dotenv(path: Path = ENV_FILE) -> dict[str, str]:
    """KEY=VALUE lines; blank lines and # comments ignored. Missing or unreadable: nothing."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return {}
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            out[key.strip()] = value.strip()
    return out


def _get(name: str, file: dict[str, str]) -> str:
    return (os.getenv(name) or file.get(name) or "").strip()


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
    # Passkeys are bound to the site's address: the browser refuses them anywhere else
    origin: str = "https://b612.letsfriggen.party"
    # Alerts (sign-ins, locks, passkey changes) go to this ntfy topic; empty turns them off
    ntfy_topic: str = ""
    ntfy_server: str = "https://ntfy.sh"

    @property
    def rp_id(self) -> str:
        """The passkey "relying party": the site's host name."""
        return self.origin.split("://", 1)[1].split(":")[0].split("/")[0]

    @classmethod
    def from_env(cls) -> "Settings":
        file = _dotenv()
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
            origin=_get("BABYLOG_ORIGIN", file) or cls.origin,
            ntfy_topic=_get("BABYLOG_NTFY_TOPIC", file),
            ntfy_server=(_get("BABYLOG_NTFY_SERVER", file) or cls.ntfy_server).rstrip("/"),
        )
