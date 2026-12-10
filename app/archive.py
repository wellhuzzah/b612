"""Off-site copy of the entries, as plain text in a private git repo.

`export_text` writes the entries as JSON, one entry per line, oldest first, so a day's changes are
a few lines in git. It holds nothing else: no accounts, passwords, two-step secrets or sessions.
Who logged an entry is kept as their display name.

`import_text` reads that file back into a database (new or existing). Entries are matched by id, so
importing twice, or into a database that already has some of them, is harmless. After losing the
server: install the app, make the two accounts again with add-user (same display names, so entries
show who logged them), then run `python -m app.manage import <file>`.

`push` is what the daily scheduled task runs: export into a clone of the repo, commit if the file
changed, push.
"""
import json
import sqlite3
import subprocess
import urllib.request
from pathlib import Path

from app import db

FORMAT = "b612-entries"
VERSION = 1
FILE = "entries.json"
GIT = r"C:\Program Files\Git\cmd\git.exe"
EVENT_COLS = ("id", "kind", "start_at", "end_at", "details", "note", "created_at", "updated_at")


def export_text(conn: sqlite3.Connection) -> str:
    conn.execute("BEGIN")  # one consistent snapshot even if a phone saves mid-export
    try:
        names = {r["id"]: r["display_name"] for r in conn.execute("SELECT id, display_name FROM users")}
        rows = conn.execute(f"SELECT {', '.join(EVENT_COLS)}, created_by, updated_by FROM events ORDER BY start_at, id").fetchall()
    finally:
        conn.rollback()
    lines = []
    for r in rows:
        entry = {c: r[c] for c in EVENT_COLS}
        entry["details"] = json.loads(r["details"])
        entry["created_by"] = names.get(r["created_by"])
        entry["updated_by"] = names.get(r["updated_by"])
        lines.append(json.dumps(entry, ensure_ascii=False, sort_keys=True))
    head = {"format": FORMAT, "version": VERSION}
    body = ",\n".join("    " + line for line in lines)
    return (
        "{\n"
        f'  "format": {json.dumps(head["format"])},\n'
        f'  "version": {head["version"]},\n'
        f'  "entries": [\n{body}\n  ]\n'
        "}\n"
    ) if lines else json.dumps({**head, "entries": []}, ensure_ascii=False, indent=2) + "\n"


def import_text(conn: sqlite3.Connection, text: str) -> int:
    data = json.loads(text)
    if data.get("format") != FORMAT or data.get("version") != VERSION:
        raise ValueError(f"not a {FORMAT} v{VERSION} file")
    ids = {r["display_name"].casefold(): r["id"] for r in conn.execute("SELECT id, display_name FROM users")}
    count = 0
    with conn:
        for e in data["entries"]:
            conn.execute(
                """INSERT INTO events (id, kind, start_at, end_at, details, note, created_by, created_at, updated_by, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET kind = excluded.kind, start_at = excluded.start_at,
                       end_at = excluded.end_at, details = excluded.details, note = excluded.note,
                       updated_by = excluded.updated_by, updated_at = excluded.updated_at""",
                (
                    e["id"], e["kind"], e["start_at"], e["end_at"], json.dumps(e["details"]), e["note"],
                    ids.get((e["created_by"] or "").casefold()), e["created_at"],
                    ids.get((e["updated_by"] or "").casefold()), e["updated_at"],
                ),
            )
            count += 1
    return count


def _git(repo: Path, *args: str) -> str:
    r = subprocess.run([GIT, "-C", str(repo), *args], capture_output=True, text=True, timeout=300)
    if r.returncode:
        raise RuntimeError(f"git {args[0]} failed ({r.returncode}): {(r.stderr or r.stdout).strip()[:300]}")
    return r.stdout


def push(conn: sqlite3.Connection, repo: Path) -> str:
    if not (repo / ".git").is_dir():
        raise RuntimeError(f"no git clone at {repo}")
    text = export_text(conn)
    (repo / FILE).write_text(text, encoding="utf-8", newline="\n")
    _git(repo, "add", FILE)
    changed = bool(_git(repo, "diff", "--cached", "--name-only").strip())
    count = len(json.loads(text)["entries"])
    if changed:
        _git(repo, "commit", "-q", "-m", f"entries as of {db.to_text(db.utc_now())} ({count} entries)")
    _git(repo, "push", "-q", "origin", "HEAD")  # every run, so a commit whose push failed is retried
    return f"committed {count} entries" if changed else f"unchanged ({count} entries), nothing committed"


def ping(url: str, ok: bool, message: str) -> None:
    target = url.rstrip("/") + ("" if ok else "/fail")
    urllib.request.urlopen(urllib.request.Request(target, data=message.encode("utf-8")), timeout=15).close()
