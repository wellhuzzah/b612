import json
import subprocess

from app import archive, db
from app.config import Settings
from tests.conftest import SECRET, add_user
from tests.test_events import ago, iso, put


def fill(client):
    put(client, {"kind": "feed", "start_at": iso(ago(hours=3)), "details": {"method": "bottle", "amount_ml": 90, "milk": "formula"}, "note": "élan"})
    put(client, {"kind": "diaper", "start_at": iso(ago(hours=2)), "details": {"wet": True}})
    put(client, {"kind": "sleep", "start_at": iso(ago(hours=1))})  # a running timer


def export(path):
    conn = db.connect(path)
    try:
        return archive.export_text(conn)
    finally:
        conn.close()


def test_export_has_entries_only(signed_in, settings):
    fill(signed_in)
    text = export(settings.db_path)
    data = json.loads(text)
    assert set(data) == {"format", "version", "entries"}
    assert [e["kind"] for e in data["entries"]] == ["feed", "diaper", "sleep"]
    assert data["entries"][0]["created_by"] == "Sam"
    assert data["entries"][2]["end_at"] is None
    assert SECRET not in text and "scrypt" not in text and "sam" not in text  # no secrets, hashes or usernames
    assert len(text.splitlines()) == 3 + 3 + 3  # one line per entry


def test_import_round_trip_and_is_repeatable(signed_in, settings, tmp_path):
    fill(signed_in)
    text = export(settings.db_path)

    fresh = Settings(db_path=tmp_path / "restored.db")
    db.init(fresh.db_path)
    add_user(fresh, "someone-new", "Sam")  # accounts are made again by hand; matched by display name
    conn = db.connect(fresh.db_path)
    try:
        assert archive.import_text(conn, text) == 3
        assert archive.import_text(conn, text) == 3  # again: updates, no duplicates
        assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 3
    finally:
        conn.close()
    assert export(fresh.db_path) == text


def test_empty_export_imports(settings, client):
    text = export(settings.db_path)
    assert json.loads(text)["entries"] == []
    conn = db.connect(settings.db_path)
    try:
        assert archive.import_text(conn, text) == 0
    finally:
        conn.close()


def test_push_commits_only_changes(signed_in, settings, tmp_path):
    def git(*args, cwd):
        return subprocess.run([archive.GIT, *args], cwd=cwd, capture_output=True, text=True, check=True).stdout

    remote, clone = tmp_path / "remote.git", tmp_path / "clone"
    git("init", "-q", "--bare", str(remote), cwd=tmp_path)
    git("clone", "-q", str(remote), str(clone), cwd=tmp_path)
    git("config", "user.name", "test", cwd=clone)
    git("config", "user.email", "test@example.invalid", cwd=clone)

    fill(signed_in)
    conn = db.connect(settings.db_path)
    try:
        assert archive.push(conn, clone).startswith("committed 3")
        assert archive.push(conn, clone).startswith("unchanged")
        put(signed_in, {"kind": "diaper", "start_at": iso(ago(minutes=5)), "details": {"dirty": True}})
        assert archive.push(conn, clone).startswith("committed 4")
    finally:
        conn.close()
    assert len(git("log", "--oneline", "HEAD", cwd=remote).splitlines()) == 2
