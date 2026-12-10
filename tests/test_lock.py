import time

from fastapi.testclient import TestClient

from app import db, guard, notify
from app.config import _dotenv
from app.main import create_app
from tests.conftest import add_user, code_now, sign_in
from tests.test_passkeys import add_passkey, alerts, passkey_sign_in

WRONG = "000000"


def wrong_code():
    return WRONG if code_now() != WRONG and code_now(-1) != WRONG and code_now(1) != WRONG else "111111"


def test_wrong_codes_after_the_right_password_lock_the_account(client, settings, monkeypatch):
    sent = alerts(monkeypatch)
    add_user(settings, "ab", "AB")
    for _ in range(guard.CODE_STRIKES):
        assert sign_in(client, "ab", code=wrong_code()).status_code == 401
    assert [t for t, _ in sent] == ["AB's sign-in locked"]
    r = sign_in(client, "ab")  # right password, right code: still refused, with the usual answer
    assert r.status_code == 401 and r.json()["detail"] == "That username, password and code don't match."

    conn = db.connect(settings.db_path)
    try:
        assert guard.locked_until(conn.execute("SELECT locked_until FROM users").fetchone())
        guard.unlock(conn, 1)
    finally:
        conn.close()
    assert sign_in(client, "ab", code=code_now(1)).status_code == 200


def test_a_locked_account_can_still_use_its_passkey(client, settings, monkeypatch):
    alerts(monkeypatch)
    add_user(settings, "ab", "AB")
    sign_in(client, "ab")
    key, _ = add_passkey(client, settings)
    with TestClient(create_app(settings)) as attacker:
        for _ in range(guard.CODE_STRIKES):
            sign_in(attacker, "ab", code=wrong_code())
    with TestClient(create_app(settings)) as phone:
        assert passkey_sign_in(phone, key).status_code == 200


def test_mistakes_reset_after_a_good_sign_in(client, settings, monkeypatch):
    sent = alerts(monkeypatch)
    add_user(settings, "ab", "AB")
    for _ in range(guard.CODE_STRIKES - 1):
        sign_in(client, "ab", code=wrong_code())
    assert sign_in(client, "ab").status_code == 200
    for _ in range(guard.CODE_STRIKES - 1):
        sign_in(client, "ab", code=wrong_code())
    assert sign_in(client, "ab", code=code_now(1)).status_code == 200
    assert not any("locked" in t for t, _ in sent)


def test_limits_survive_a_restart(settings):
    db.init(settings.db_path)
    add_user(settings, "ab", "AB")
    with TestClient(create_app(settings)) as c:
        for _ in range(guard.LIMITS[0][0]):
            assert sign_in(c, "ab", password="guess").status_code == 401
    with TestClient(create_app(settings)) as c:  # the service restarted
        assert sign_in(c, "ab").status_code == 429


def test_daily_cap_pauses_sign_in_and_alerts(client, settings, monkeypatch):
    sent = alerts(monkeypatch)
    add_user(settings, "ab", "AB")
    daily = guard.LIMITS[-1][0]
    conn = db.connect(settings.db_path)
    try:
        hours_ago = time.time() - 3 * 3600  # spread out, so the 15-minute limit isn't what stops it
        for i in range(daily - 1):
            guard.fail(conn, "user:ab", now=hours_ago + i)
    finally:
        conn.close()
    assert sign_in(client, "ab", password="guess").status_code == 401
    assert "Sign-in paused for AB" in [t for t, _ in sent]
    r = sign_in(client, "ab")
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 15 * 60


def test_alerts_are_off_without_a_webhook(settings):
    assert notify.send(settings, "title", "message") is False


def test_env_file(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text("# alerts\nBABYLOG_DISCORD_WEBHOOK = https://x\n\nOTHER=x=y\n", encoding="utf-8")
    assert _dotenv(f) == {"BABYLOG_DISCORD_WEBHOOK": "https://x", "OTHER": "x=y"}
    assert _dotenv(tmp_path / "missing") == {}
