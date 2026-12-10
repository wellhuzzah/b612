"""Accounts and maintenance, run on the server from the project folder:

    venv\\Scripts\\python.exe -m app.manage add-user <username> --name "<name shown in the app>"
    venv\\Scripts\\python.exe -m app.manage set-password <username>
    venv\\Scripts\\python.exe -m app.manage reset-2fa <username>      (new phone, lost authenticator)
    venv\\Scripts\\python.exe -m app.manage list-users
    venv\\Scripts\\python.exe -m app.manage sign-out <username>      (every phone; e.g. a lost phone)
    venv\\Scripts\\python.exe -m app.manage sign-out-phone <id>      (one phone; ids from list-users)
    venv\\Scripts\\python.exe -m app.manage unlock <username>        (after wrong codes locked it)
    venv\\Scripts\\python.exe -m app.manage remove-passkey <id>      (ids from list-users)
    venv\\Scripts\\python.exe -m app.manage notify-setup             (save the Discord webhook for alerts)
    venv\\Scripts\\python.exe -m app.manage notify-test
    venv\\Scripts\\python.exe -m app.manage backup [--dir <folder>]
    venv\\Scripts\\python.exe -m app.manage export <file>          (entries as plain text; app/archive.py)
    venv\\Scripts\\python.exe -m app.manage import <file>          (restore entries from an export)
    venv\\Scripts\\python.exe -m app.manage push-archive <clone> [--ping <url>]   (the daily off-site copy)

Passwords are typed at a hidden prompt, never given on the command line (which would keep them
in the shell history). add-user and reset-2fa show a QR code for an authenticator app once, in
the terminal; it is not saved anywhere else. Run them where only you can see the screen.
"""
import argparse
import getpass
import sys
from pathlib import Path

from app import archive, backup, db, guard, notify, security
from app.config import ENV_FILE
from app.auth import SESSION_ID_LEN as PHONE_ID_LEN, device_name  # the same short phone id the app's Settings shows
from app.config import Settings

MIN_PASSWORD = 12


def local_time(text: str | None) -> str:
    if not text:
        return "never"
    return db.from_text(text).astimezone().strftime("%b %d, %I:%M %p").replace(" 0", " ")


def passkeys(conn, user_id: int) -> list[dict]:
    rows = conn.execute("SELECT id, name, created_at, last_used_at FROM passkeys WHERE user_id = ? ORDER BY created_at", (user_id,)).fetchall()
    return [{"id": r["id"], "name": r["name"], "added": local_time(r["created_at"]), "last_used": local_time(r["last_used_at"])} for r in rows]


def phones(conn, user_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT token_hash, created_at, last_seen_at, user_agent FROM sessions WHERE user_id = ? ORDER BY last_seen_at DESC",
        (user_id,),
    ).fetchall()
    return [
        {"id": r["token_hash"][:PHONE_ID_LEN], "device": device_name(r["user_agent"] or ""),
         "signed_in": local_time(r["created_at"]), "last_used": local_time(r["last_seen_at"])}
        for r in rows
    ]


def _ask_password() -> str:
    while True:
        password = getpass.getpass(f"Password ({MIN_PASSWORD}+ characters; a few random words work well): ")
        if len(password) < MIN_PASSWORD:
            print(f"Too short: use at least {MIN_PASSWORD} characters.")
            continue
        if getpass.getpass("Same password again: ") != password:
            print("Those don't match. Try again.")
            continue
        return password


def _enroll(username: str) -> str:
    """Show a new authenticator secret and return it once a code from it checks out."""
    secret = security.totp_new_secret()
    uri = security.totp_uri(secret, username)
    print(f"\nTwo-step sign-in for {username}. In an authenticator app (on iPhone: Settings > Passwords,")
    print("the account's entry > Set Up Verification Code; or Google Authenticator, 1Password...),")
    print("scan this code:\n")
    try:
        import segno

        sys.stdout.reconfigure(encoding="utf-8")  # the QR is drawn with block characters
        segno.make(uri, error="m").terminal(compact=True, border=2)
    except Exception:
        print("(QR code unavailable here; enter the key below instead)")
    grouped = " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))
    print(f"\nOr enter this key by hand: {grouped}\n")
    while True:
        code = input("Code the app shows now (blank to give up): ").strip()
        if not code:
            raise SystemExit("Not saved.")
        if security.totp_match(secret, code, None) is not None:
            print("That works.")
            return secret
        print("That code doesn't match. Check the phone's clock is set automatically, and try the next code.")


def _notify_setup(settings) -> int:
    """Ask for the Discord webhook URL at a hidden prompt, check it, save it in .env, send a test."""
    print("Alerts go to a Discord channel through a webhook. To make one (once):")
    print("  1. In Discord, make a private server just for the two of you (or use a private channel).")
    print("  2. Channel settings (the gear) > Integrations > Webhooks > New Webhook > Copy Webhook URL.")
    print("  3. Paste it below. It's hidden as you paste; it isn't shown or logged anywhere.")
    print("  4. In the Discord app on each phone, set that channel's notifications to All Messages.\n")
    if settings.discord_webhook:
        print("A webhook is already saved; pasting a new one replaces it. Enter to keep it.")
    url = getpass.getpass("Webhook URL: ").strip()
    if not url:
        print("Unchanged.")
        return 0
    if not notify.valid_webhook(url):
        print("That doesn't look like a Discord webhook URL (https://discord.com/api/webhooks/...). Not saved.")
        return 1
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    lines = [ln for ln in lines if not ln.strip().startswith(("BABYLOG_DISCORD_WEBHOOK=", "BABYLOG_NTFY_", "# ntfy"))]
    lines += ["# Discord webhook for B-612 alerts. Private: anyone with it can post to the channel.", f"BABYLOG_DISCORD_WEBHOOK={url}"]
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Saved in {ENV_FILE}.")
    tested = type(settings)(**{**settings.__dict__, "discord_webhook": url})
    if notify.send(tested, "B-612 alerts are on", "Sign-ins, locks and passkey changes will show up here.", wait=True):
        print("A test message is in the channel now.")
    else:
        print("Discord didn't accept a test message. Check the URL (or that the webhook still exists) and try again.")
        return 1
    print("Restart the service so it uses the webhook:  Restart-Service b612")
    return 0


def _push_archive(conn, repo: Path, ping_url: str | None) -> int:
    """One line per run in logs/archive.log; exit 1 on failure so the scheduled task shows it."""
    log_file = Path(__file__).resolve().parent.parent / "logs" / "archive.log"
    try:
        message, ok = archive.push(conn, repo), True
    except Exception as e:
        message, ok = f"FAIL {type(e).__name__}: {e}"[:400], False
    if ping_url:
        try:
            archive.ping(ping_url, ok, message)
        except Exception as e:
            message += f"; ping failed: {type(e).__name__}"
    with log_file.open("a", encoding="utf-8") as f:
        f.write(f"{db.to_text(db.utc_now())} {message}\n")
    print(message)
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.manage", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add-user", help="create an account")
    add.add_argument("username")
    add.add_argument("--name", required=True, help="the name the app shows, e.g. on entries this person logged")
    pw = sub.add_parser("set-password", help="change a password and sign that account out everywhere")
    pw.add_argument("username")
    sub.add_parser("list-users", help="accounts and their signed-in phones")
    tf = sub.add_parser("reset-2fa", help="set up two-step sign-in again and sign that account out everywhere")
    tf.add_argument("username")
    out = sub.add_parser("sign-out", help="sign an account out on every phone")
    out.add_argument("username")
    one = sub.add_parser("sign-out-phone", help="sign out one phone, by the id list-users shows")
    one.add_argument("id")
    un = sub.add_parser("unlock", help="allow password sign-in again after wrong codes locked it")
    un.add_argument("username")
    rp = sub.add_parser("remove-passkey", help="remove a passkey, by the id list-users shows")
    rp.add_argument("id")
    sub.add_parser("notify-setup", help="save the Discord webhook for alerts (hidden prompt), then test it")
    sub.add_parser("notify-test", help="send a test alert")
    bk = sub.add_parser("backup", help="copy the database now")
    bk.add_argument("--dir", help="where to put the copy (default: BABYLOG_BACKUP_DIR)")
    ex = sub.add_parser("export", help="write the entries to a text file (no accounts or secrets)")
    ex.add_argument("file")
    im = sub.add_parser("import", help="add or update entries from an export file")
    im.add_argument("file")
    ar = sub.add_parser("push-archive", help="export into a git clone, commit if changed, push")
    ar.add_argument("repo", help="folder of the clone, e.g. C:\\projects\\b612-archive")
    ar.add_argument("--ping", help="healthchecks.io URL: pinged on success, <url>/fail on failure")
    args = parser.parse_args(argv)

    settings = Settings.from_env()
    db.init(settings.db_path)
    conn = db.connect(settings.db_path)
    try:
        if args.command == "add-user":
            if conn.execute("SELECT 1 FROM users WHERE username = ?", (args.username,)).fetchone():
                print(f"{args.username} already exists; use set-password to change the password.")
                return 1
            password = _ask_password()
            secret = _enroll(args.username)
            with conn:
                conn.execute(
                    """INSERT INTO users (username, display_name, password_hash, totp_secret, created_at)
                       VALUES (?, ?, ?, ?, ?)""",
                    (args.username, args.name.strip(), security.hash_password(password), secret, db.to_text(db.utc_now())),
                )
            print(f"Created {args.username} ({args.name.strip()}).")

        elif args.command == "reset-2fa":
            row = conn.execute("SELECT id FROM users WHERE username = ?", (args.username,)).fetchone()
            if row is None:
                print(f"No account called {args.username}.")
                return 1
            secret = _enroll(args.username)
            with conn:
                conn.execute("UPDATE users SET totp_secret = ?, totp_last_step = NULL WHERE id = ?", (secret, row["id"]))
                signed_out = conn.execute("DELETE FROM sessions WHERE user_id = ?", (row["id"],)).rowcount
            print(f"Two-step sign-in set up again; signed out on {signed_out} phone(s). Delete the old entry from the old app.")

        elif args.command == "set-password":
            row = conn.execute("SELECT id FROM users WHERE username = ?", (args.username,)).fetchone()
            if row is None:
                print(f"No account called {args.username}.")
                return 1
            password = _ask_password()
            with conn:
                conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (security.hash_password(password), row["id"]))
                signed_out = conn.execute("DELETE FROM sessions WHERE user_id = ?", (row["id"],)).rowcount
            print(f"Password changed; signed out on {signed_out} phone(s).")

        elif args.command == "list-users":
            rows = conn.execute(
                "SELECT id, username, display_name, totp_secret IS NOT NULL AS two_step, locked_until FROM users ORDER BY id"
            ).fetchall()
            if not rows:
                print("No accounts yet. Make one with add-user.")
            for r in rows:
                two_step = "two-step on" if r["two_step"] else "NO TWO-STEP: can't sign in"
                lock = guard.locked_until(r)
                locked = f", PASSWORD SIGN-IN LOCKED until {local_time(lock)}" if lock else ""
                signed_in = phones(conn, r["id"])
                print(f"{r['username']} ({r['display_name']}), {two_step}{locked}, signed in on {len(signed_in)} phone(s)")
                for ph in signed_in:
                    print(f"    {ph['id']}  {ph['device']:<26} signed in {ph['signed_in']}, last used {ph['last_used']}")
                for pk in passkeys(conn, r["id"]):
                    print(f"    passkey in {pk['name']}, added {pk['added']}, last used {pk['last_used']}  id {pk['id']}")

        elif args.command == "sign-out":
            row = conn.execute("SELECT id FROM users WHERE username = ?", (args.username,)).fetchone()
            if row is None:
                print(f"No account called {args.username}.")
                return 1
            with conn:
                count = conn.execute("DELETE FROM sessions WHERE user_id = ?", (row["id"],)).rowcount
            print(f"Signed {args.username} out on {count} phone(s).")

        elif args.command == "sign-out-phone":
            phone_id = args.id.strip().lower()
            if len(phone_id) != PHONE_ID_LEN or any(c not in "0123456789abcdef" for c in phone_id):
                print("That isn't a phone id; list-users shows them.")
                return 1
            with conn:
                count = conn.execute("DELETE FROM sessions WHERE substr(token_hash, 1, ?) = ?", (PHONE_ID_LEN, phone_id)).rowcount
            print("Signed that phone out." if count else "No phone with that id is signed in.")
            return 0 if count else 1

        elif args.command == "unlock":
            row = conn.execute("SELECT id FROM users WHERE username = ?", (args.username,)).fetchone()
            if row is None:
                print(f"No account called {args.username}.")
                return 1
            guard.unlock(conn, row["id"])
            guard.clear(conn, "user:" + args.username.lower())
            print(f"{args.username} can sign in with a password again. If you didn't cause the lock, change the password too.")

        elif args.command == "remove-passkey":
            with conn:
                count = conn.execute("DELETE FROM passkeys WHERE id = ?", (args.id.strip(),)).rowcount
            print("Passkey removed. Also delete it from the phone or password manager." if count else "No passkey with that id.")
            return 0 if count else 1

        elif args.command == "notify-setup":
            return _notify_setup(settings)

        elif args.command == "notify-test":
            if not settings.discord_webhook:
                print("Alerts are off: run notify-setup first.")
                return 1
            if not notify.send(settings, "B-612 test", "Alerts from B-612 reach this channel.", wait=True):
                print("Discord didn't accept it. Check the webhook with notify-setup.")
                return 1
            print("Sent. It should be in the Discord channel now.")

        elif args.command == "backup":
            dest = Path(args.dir) if args.dir else settings.backup_dir
            if dest is None:
                print("Give --dir, or set BABYLOG_BACKUP_DIR.")
                return 1
            print(f"Wrote {backup.run_backup(settings.db_path, dest, settings.backup_keep)}")

        elif args.command == "export":
            Path(args.file).write_text(archive.export_text(conn), encoding="utf-8", newline="\n")
            print(f"Wrote {args.file}")

        elif args.command == "import":
            count = archive.import_text(conn, Path(args.file).read_text(encoding="utf-8"))
            print(f"Imported {count} entries (added or updated; nothing deleted).")

        elif args.command == "push-archive":
            return _push_archive(conn, Path(args.repo), args.ping)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
