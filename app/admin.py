"""A menu for looking after the accounts, run on the server only (admin.cmd starts it).

Every action is a command from app/manage.py, so passwords are still typed at a hidden prompt
and two-step QR codes are shown once, here in the terminal. None of this is reachable from the
website.
"""
import os
import sys
from pathlib import Path

from app import db, guard, manage
from app.config import Settings

BACKUP_DIR = os.getenv("BABYLOG_BACKUP_DIR") or r"D:\Backup\b612"  # where the service keeps its daily copies

MENU = [
    ("1", "Refresh the list"),
    ("2", "Add an account"),
    ("3", "Change a password (signs that account out on every phone)"),
    ("4", "Reset two-step sign-in (new phone, or lost authenticator app)"),
    ("5", "Sign out one phone"),
    ("6", "Sign an account out on every phone (a lost phone)"),
    ("7", "Back up the database now"),
    ("8", "Unlock an account (after wrong codes locked password sign-in)"),
    ("9", "Remove a passkey"),
    ("a", "Alerts: how to get them on a phone, or send a test"),
    ("q", "Quit"),
]


def accounts() -> list[dict]:
    settings = Settings.from_env()
    db.init(settings.db_path)
    conn = db.connect(settings.db_path)
    try:
        rows = conn.execute(
            "SELECT id, username, display_name, totp_secret IS NOT NULL AS two_step, locked_until FROM users ORDER BY id"
        ).fetchall()
        return [
            {**dict(r), "locked": guard.locked_until(r), "phones": manage.phones(conn, r["id"]), "passkeys": manage.passkeys(conn, r["id"])}
            for r in rows
        ]
    finally:
        conn.close()


def show(accts: list[dict]) -> None:
    print("\nAccounts and signed-in phones")
    print("-----------------------------")
    if not accts:
        print("  No accounts yet.")
    for a in accts:
        two_step = "" if a["two_step"] else "  NO TWO-STEP: can't sign in"
        locked = f"  PASSWORD SIGN-IN LOCKED until {manage.local_time(a['locked'])}" if a["locked"] else ""
        print(f"  {a['username']} ({a['display_name']}){two_step}{locked}")
        if not a["phones"]:
            print("      not signed in anywhere")
        for ph in a["phones"]:
            print(f"      {ph['device']:<26} signed in {ph['signed_in']}, last used {ph['last_used']}")
        for pk in a["passkeys"]:
            print(f"      passkey in {pk['name']:<15} added {pk['added']}, last used {pk['last_used']}")


def pick(options: list, label, prompt: str):
    """Numbered choice; blank or anything else cancels."""
    if not options:
        print("  Nothing to choose from.")
        return None
    for i, o in enumerate(options, 1):
        print(f"  {i}  {label(o)}")
    answer = input(f"{prompt} (number, or Enter to cancel): ").strip()
    if answer.isdigit() and 1 <= int(answer) <= len(options):
        return options[int(answer) - 1]
    print("  Cancelled.")
    return None


def confirm(question: str) -> bool:
    return input(f"{question} (y/N): ").strip().lower() in ("y", "yes")


def run(*argv: str) -> None:
    try:
        manage.main(list(argv))
    except SystemExit as e:  # e.g. leaving the two-step code blank: "Not saved."
        if e.code not in (None, 0):
            print(e.code if isinstance(e.code, str) else "Stopped.")


def main() -> int:
    os.chdir(Path(__file__).resolve().parent.parent)  # data\, logs\ are relative to the project
    print("B-612 admin. Runs on this machine only; nothing here is on the website.")
    accts = accounts()
    show(accts)
    while True:
        print()
        for key, text in MENU:
            print(f"  {key}  {text}")
        choice = input("Choose: ").strip().lower()
        print()
        try:
            if choice == "q":
                return 0
            elif choice == "2":
                username = input("Username (what you type to sign in; initials are fine): ").strip()
                name = input("Name shown on entries this person logs: ").strip()
                if username and name:
                    run("add-user", username, "--name", name)
                else:
                    print("  Cancelled.")
            elif choice in ("3", "4", "6"):
                verb = {"3": "Change whose password?", "4": "Reset whose two-step sign-in?", "6": "Sign out which account everywhere?"}[choice]
                acct = pick(accts, lambda a: f"{a['username']} ({a['display_name']}), on {len(a['phones'])} phone(s)", verb)
                if acct and choice == "3":
                    run("set-password", acct["username"])
                elif acct and choice == "4":
                    if confirm(f"This signs {acct['username']} out on every phone and shows a new QR code to scan. Go on?"):
                        run("reset-2fa", acct["username"])
                elif acct and choice == "6":
                    if confirm(f"Sign {acct['username']} out on all {len(acct['phones'])} phone(s)?"):
                        run("sign-out", acct["username"])
            elif choice == "5":
                signed_in = [(a, ph) for a in accts for ph in a["phones"]]
                found = pick(signed_in, lambda x: f"{x[0]['username']}: {x[1]['device']}, last used {x[1]['last_used']}", "Sign out which phone?")
                if found:
                    run("sign-out-phone", found[1]["id"])
            elif choice == "7":
                run("backup", "--dir", BACKUP_DIR)
            elif choice == "8":
                locked = [a for a in accts if a["locked"]]
                if not locked:
                    print("  No account is locked.")
                else:
                    acct = pick(locked, lambda a: f"{a['username']} ({a['display_name']}), locked until {manage.local_time(a['locked'])}", "Unlock which?")
                    if acct:
                        run("unlock", acct["username"])
            elif choice == "9":
                keys = [(a, pk) for a in accts for pk in a["passkeys"]]
                found = pick(keys, lambda x: f"{x[0]['username']}: passkey in {x[1]['name']}, last used {x[1]['last_used']}", "Remove which passkey?")
                if found and confirm(f"Remove {found[0]['username']}'s passkey in {found[1]['name']}?"):
                    run("remove-passkey", found[1]["id"])
            elif choice == "a":
                print("  1  Show how to get alerts on a phone (shows the private topic name)")
                print("  2  Send a test alert")
                sub = input("Choose (or Enter to cancel): ").strip()
                if sub == "1":
                    run("notify-setup")
                elif sub == "2":
                    run("notify-test")
            elif choice != "1":
                print("  Pick one of the options listed.")
                continue
        except (KeyboardInterrupt, EOFError):
            print("\n  Cancelled.")
        accts = accounts()
        show(accts)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        print()
        sys.exit(0)
