from app import admin, db, manage
from tests.conftest import add_user, sign_in

IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148"


def session_count(settings):
    conn = db.connect(settings.db_path)
    try:
        return conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    finally:
        conn.close()


def test_list_users_shows_each_phone_and_one_can_be_signed_out(client, settings, monkeypatch, capsys):
    monkeypatch.setenv("BABYLOG_DB", str(settings.db_path))
    add_user(settings, "ab", "AB")
    client.headers["User-Agent"] = IPHONE
    assert sign_in(client, "ab").status_code == 200

    assert manage.main(["list-users"]) == 0
    out = capsys.readouterr().out
    assert "ab (AB), two-step on, signed in on 1 phone(s)" in out
    assert "iPhone, home-screen app" in out
    phone_id = out.split("\n")[1].split()[0]
    assert len(phone_id) == 16

    assert manage.main(["sign-out-phone", "not-an-id"]) == 1
    assert manage.main(["sign-out-phone", "0" * 16]) == 1
    assert session_count(settings) == 1
    assert manage.main(["sign-out-phone", phone_id]) == 0
    assert session_count(settings) == 0
    assert client.get("/auth/me").status_code == 401  # that phone is signed out


def test_admin_menu_lists_and_signs_out_a_phone(client, settings, monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("BABYLOG_DB", str(settings.db_path))
    monkeypatch.setattr(admin, "BACKUP_DIR", str(tmp_path / "backups"))
    add_user(settings, "ab", "AB")
    assert sign_in(client, "ab").status_code == 200
    answers = iter(["5", "1", "7", "6", "1", "n", "zz", "q"])  # one phone out, a backup, a declined sign-out, a typo, quit
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))

    assert admin.main() == 0
    out = capsys.readouterr().out
    assert "ab: " in out and "Signed that phone out." in out
    assert "Pick one of the options listed." in out
    assert session_count(settings) == 0
    assert len(list((tmp_path / "backups").glob("babylog_*.db"))) == 1


def test_unlock_and_remove_passkey_from_the_server(client, settings, monkeypatch, capsys):
    from app import guard
    from tests.test_passkeys import add_passkey, alerts

    alerts(monkeypatch)
    monkeypatch.setenv("BABYLOG_DB", str(settings.db_path))
    add_user(settings, "ab", "AB")
    assert sign_in(client, "ab").status_code == 200
    _, listed = add_passkey(client, settings)
    conn = db.connect(settings.db_path)
    try:
        with conn:
            conn.execute("UPDATE users SET locked_until = '2999-01-01T00:00:00Z'")
    finally:
        conn.close()

    assert manage.main(["list-users"]) == 0
    out = capsys.readouterr().out
    assert "PASSWORD SIGN-IN LOCKED" in out and "passkey in Bitwarden" in out
    assert manage.main(["unlock", "ab"]) == 0
    assert manage.main(["remove-passkey", listed["id"]]) == 0
    assert manage.main(["remove-passkey", listed["id"]]) == 1
    conn = db.connect(settings.db_path)
    try:
        assert guard.locked_until(conn.execute("SELECT locked_until FROM users").fetchone()) is None
        assert conn.execute("SELECT COUNT(*) FROM passkeys").fetchone()[0] == 0
    finally:
        conn.close()
