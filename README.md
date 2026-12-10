# B-612

A private baby log for two parents: feeds (bottle or nursing), sleep and diapers, made for a phone
in one hand at 3am. Live at https://b612.letsfriggen.party. The theme is *Le Petit Prince*; the
book's illustrations can be dropped into `art\` (below).

The **Summary** tab answers a doctor's questions for the last day, 3 days, week, 2 weeks or month:
feeds a day, time between feeds, bottle amount a day, formula/breast-milk split, nursing length and
sides, wet and dirty diapers a day, sleep a day and the longest stretch, and a day-by-day table.
When entries begin partway into the range (a newborn's first days), the daily figures count from
the first entry and say so. **Share summary** sends those figures as text (or copies them);
**Export CSV** sends every entry in the range as a spreadsheet file, in the phone's time zone. Both
are made on the phone from entries it already has (`ui/src/lib/report.js`); nothing new on the server.

- **API:** FastAPI on `127.0.0.1:8002` (service `b612`), SQLite in `data\babylog.db` (`app\`).
- **UI:** React and Vite (`ui\`), built to `ui\dist`, which Caddy serves. It can be added to a
  phone's home screen, saves entries instantly, and keeps them in a queue while there is no signal.
- **Accounts:** exactly the ones made with the CLI below. There is no sign-up page.

## Who can get in

Only someone with an account's username, its password *and* the phone holding its authenticator,
or with one of the account's passkeys (Face ID, a fingerprint, or a password manager). On this
machine, only SYSTEM, the Windows account Archibald and the service can read the data.

- **Sign-in** needs the password and a 6-digit code from an authenticator app (TOTP, RFC 6238).
  An account with no authenticator cannot sign in. Each code works once. Failures all get the
  same answer, and the log records why each one failed, with the client IP.
- **Passkeys** (`app/passkeys.py`, WebAuthn): Face ID, Touch ID, a fingerprint, or a password
  manager such as iCloud Keychain or Bitwarden. Bound to `b612.letsfriggen.party` (the browser
  enforces it, so they can't be phished), and Face ID or the phone's passcode is required each
  time. The server stores only public keys. Adding one needs a signed-in phone **and** the
  account's current 6-digit code, so a stolen session alone can't plant one. Settings lists both
  accounts' passkeys and can remove any; so can `admin.cmd`.
- **Guessing** (`app/guard.py`): every failure is recorded in the database against the client IP
  and the username, so a restart forgets nothing. Either one is refused once it has 10 failures in
  any 15 minutes, or 30 in any 24 hours. Passwords are hashed with scrypt (N=2^15, r=8, p=3).
- **Lock:** the right password with a wrong code 3 times in a row (someone else knows the
  password) turns off password sign-in for that account for 24 hours and sends an alert. Passkeys
  still work, so the owner isn't shut out. The refusal reads the same as any other, so it doesn't
  confirm the password was right. Unlock early with `admin.cmd`; then change the password.
- **Alerts** (Discord, below): every new sign-in, a lock, an account reaching 30 failures in a day,
  and any passkey added or removed.
- **Sessions:** the cookie is `__Host-`, `HttpOnly`, `Secure`, `SameSite=Strict`. The database
  keeps only a SHA-256 of each token. A session stays valid while the phone uses the app, ends
  after 180 days unused, and ends at once on sign-out. Settings lists every signed-in phone for
  both accounts and can sign any of them out.
- **Requests:** every `/api` route except `/health` and sign-in needs a session. Writes whose
  `Origin` is another site are refused, and responses are `no-store`. Caddy adds HSTS, a
  same-origin CSP, COOP/CORP `same-origin`, `noindex`, and 404s for the API docs. Plain http
  redirects to https.
- **Data at rest:** `data\`, `logs\`, `art\` and `D:\Backup\b612` grant only SYSTEM, Archibald
  and `NT SERVICE\b612` (read-only on `art\`). Inheritance is off on all four, so the open ACL
  on D: does not apply. Caddy's log for this site is `C:\caddy\logs\b612\`, under the same
  restriction with `NT SERVICE\caddy`. Caddy redacts cookies in its log.
- **Checked 2026-12-10:** all of the above was tested against the live site, and passkeys
  end-to-end in Edge with a virtual authenticator (add, autofill sign-in, button sign-in).
  `pip-audit` and `npm audit` found nothing.

## Alerts (Discord)

Alerts are posted to a Discord channel through a *webhook*: a private URL that can post into that
one channel (it can't read it). The Discord app on each phone then notifies you like any message.

1. In Discord, make a private server just for the two of you (or a private channel in one).
2. Channel settings (gear) > **Integrations** > **Webhooks** > **New Webhook** > **Copy Webhook URL**.
3. Run `admin.cmd` > **a** > **1** and paste it at the hidden prompt. It's checked, saved in `.env`
   (`BABYLOG_DISCORD_WEBHOOK`) and a test message is posted. Then `Restart-Service b612`.
4. On each phone, set that channel's notifications to **All Messages**.

`admin.cmd` > **a** > **2** sends another test. Ordinary alerts (sign-ins, passkeys) are blue cards;
urgent ones (a lock, the daily cap) are red and mention `@everyone`, so they come through even if the
channel is set to mentions only. Messages say who, on what kind of device and from which IP address;
never anything about the baby. Discord keeps the messages as channel history. Anyone with the URL
can post to the channel, so `.env` is readable only by SYSTEM, Archibald and `NT SERVICE\b612`, and
is not in git; if the URL ever leaks, delete the webhook in Discord and make a new one. Without a
webhook, alerts are simply off.

If `.env` is ever made again by hand, lock it down the same way:
`icacls .env /inheritance:r /grant:r "SYSTEM:F" "DESKTOP-ICJ60E0\Archibald:F" "NT SERVICE\b612:R"`

## Accounts (on the server, in the project folder, where only you can see the screen)

**`admin.cmd`** (double-click it, or run it in a terminal here) opens a menu: the accounts and
each signed-in phone, add an account, change a password, reset two-step sign-in, sign out one
phone or every phone of an account, back up now, unlock an account, remove a passkey, and set up
or test alerts. It only runs the commands below, so it works
only on this machine and adds nothing to the website.

```powershell
venv\Scripts\python.exe -m app.manage add-user <username> --name "<name shown in the app>"
venv\Scripts\python.exe -m app.manage set-password <username>    # also signs them out everywhere
venv\Scripts\python.exe -m app.manage reset-2fa <username>       # new phone or lost authenticator
venv\Scripts\python.exe -m app.manage list-users                # with each phone and its id
venv\Scripts\python.exe -m app.manage sign-out <username>        # every phone
venv\Scripts\python.exe -m app.manage sign-out-phone <id>        # one phone
```

`add-user` asks for the password at a hidden prompt (at least 12 characters; a few random words
work well). It then shows a QR code for the authenticator app and saves the account only once a
code from the app checks out. On iPhone: Settings > Passwords > the entry for this site > Set Up
Verification Code. The Passwords app then fills in the code at sign-in. Initials are fine as
usernames: the password and the code are what keep people out.

If a phone is lost: sign it out from Settings on the other phone (or `sign-out`), then run
`reset-2fa` for that account, and `set-password` if the password was saved on it.

## Illustrations

Put image files in `C:\projects\b612\art\` (PNG, JPEG or WebP), named after their slot:

| File | Where it shows |
|---|---|
| `hero.*` | Top of the home screen (in place of the drawn planet) |
| `feed.*`, `sleep.*`, `diaper.*` | The header of each sheet |
| `summary.*` | Top of the Summary tab, as a rounded banner (an opaque picture is fine here) |
| `settings.*` | Top of the Settings sheet |
| `empty.*` | Beside "Nothing logged" on History and Summary |

The served files are trimmed or cropped copies; the originals are kept beside them as
`original-*`. An opaque picture in a sheet shows as a small rounded card.

They are served only to signed-in phones, never as public files, and `art\` is not in git. A slot
with no file shows the app's own drawing. Images with transparent backgrounds look best on the
dark theme. The sign-in screen and the home-screen icon load before anyone signs in, so they
always use the original drawings.

## Backups and restore

While the service runs it copies the database to `D:\Backup\b612` about once a day and keeps
the newest 60. `python -m app.manage backup` makes one now. To restore: `Stop-Service b612`,
copy a backup over `data\babylog.db`, delete `data\babylog.db-wal` and `data\babylog.db-shm` if
present, then `Start-Service b612`.

**Off-site:** the scheduled task `B-612 Archive Push` (daily 03:45, as Archibald) runs
`python -m app.manage push-archive C:\projects\b612-archive`. It writes the entries as plain
text (`entries.json`: one line per entry and nothing else; no accounts, passwords, two-step
secrets or sessions) into that clone of the private repo
`github.com/wellhuzzah/b612-backup`,
commits only when something changed, and pushes. One line per run goes to `logs\archive.log`.
The clone folder grants only SYSTEM and Archibald. Add `--ping <healthchecks.io URL>` to the
task's arguments to be told when it stops working.

To rebuild from it after losing the server: set up the app, make the two accounts again with
`add-user` (same display names, so entries show who logged them), then
`python -m app.manage import entries.json`. Import adds or updates by entry id and never deletes,
so it is safe to repeat. `python -m app.manage export <file>` writes the same file by hand.

## Development

```powershell
cd C:\projects\b612
venv\Scripts\python.exe -m pip install -r requirements.txt pytest httpx
venv\Scripts\python.exe -m pytest -q

# a scratch API beside the live one, cookies allowed over plain http
$env:BABYLOG_DB = "$env:TEMP\babylog-dev.db"; $env:BABYLOG_COOKIE_SECURE = "0"
venv\Scripts\python.exe -m app.manage add-user dev --name Dev
venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8012 --reload

# UI dev server on http://127.0.0.1:5175, proxying /api to that API as Caddy does
cd ui; npm install; $env:API_PORT = "8012"; npm run dev
```

**`npm run build` writes `ui\dist`, which is the live site.** For a test build use
`npx vite build --outDir <scratch> --emptyOutDir`.

| Variable | Default | Meaning |
|---|---|---|
| `BABYLOG_DB` | `data\babylog.db` | Database file |
| `BABYLOG_ART_DIR` | `art` | Illustrations |
| `BABYLOG_BACKUP_DIR` | unset (no automatic backups) | Folder for the daily copy (the service: `D:\Backup\b612`) |
| `BABYLOG_BACKUP_KEEP` | `60` | Copies kept |
| `BABYLOG_COOKIE_SECURE` | `1` | `0` only for local http development |
| `BABYLOG_SESSION_IDLE_DAYS` | `180` | Days unused before a phone must sign in again |
| `API_DOCS` | `0` | `1` serves `/docs` (local debugging only) |

## How it is deployed

- **DNS:** Porkbun CNAME `b612` -> `theleague.letsfriggen.party`, so theleague's DDNS updater
  keeps it current. If that record is ever renamed or deleted, b612 stops resolving with it.
- **Service** `b612`: NSSM, `NT SERVICE\b612`, Auto. It runs
  `venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8002 --no-server-header`
  with env `PYTHONUNBUFFERED=1` and `BABYLOG_BACKUP_DIR=D:\Backup\b612`. Log
  `logs\service.log`, rotated at 10 MB.
- **Caddy:** the `b612.letsfriggen.party` block in `C:\caddy\Caddyfile`. The file as it was
  before this site: `C:\caddy\Caddyfile.bak-20261210-pre-b612`.
- Changes and how to undo them: `C:\Projects\machine-audit\CHANGELOG.md` (2026-12-10).
