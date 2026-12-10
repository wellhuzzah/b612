"""Copies of the database: one a day while the API runs, plus `python -m app.manage backup`.

Each copy is a complete, consistent SQLite file (made with SQLite's online backup, safe while the
app is writing). To restore: stop the service, replace data\\babylog.db with a copy (delete any
babylog.db-wal and babylog.db-shm beside it), and start the service.
"""
import asyncio
import logging
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

log = logging.getLogger("babylog")

PATTERN = "babylog_*.db"
EVERY = timedelta(hours=23)


def run_backup(db_path: Path, dest_dir: Path, keep: int) -> Path:
    """Write a copy into dest_dir, then delete all but the newest `keep` copies."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    final = dest_dir / f"babylog_{datetime.now():%Y-%m-%d_%H%M%S}.db"
    partial = final.with_name(final.name + ".partial")
    source = sqlite3.connect(db_path)
    try:
        target = sqlite3.connect(partial)
        try:
            source.backup(target)
        finally:
            target.close()
    finally:
        source.close()
    partial.replace(final)
    for old in sorted(dest_dir.glob(PATTERN))[:-keep]:
        old.unlink()
    return final


def last_backup_age(dest_dir: Path) -> timedelta | None:
    copies = sorted(dest_dir.glob(PATTERN)) if dest_dir.is_dir() else []
    if not copies:
        return None
    return datetime.now() - datetime.fromtimestamp(copies[-1].stat().st_mtime)


async def backup_loop(db_path: Path, dest_dir: Path, keep: int, stop: asyncio.Event) -> None:
    """Check hourly; make a copy when the newest is about a day old (or there is none)."""
    while not stop.is_set():
        try:
            age = await asyncio.to_thread(last_backup_age, dest_dir)
            if age is None or age > EVERY:
                path = await asyncio.to_thread(run_backup, db_path, dest_dir, keep)
                log.info("backup written: %s", path)
        except Exception:
            log.exception("backup failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=3600)
        except TimeoutError:
            pass
