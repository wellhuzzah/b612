from fastapi.testclient import TestClient

from app import notify
from app.main import create_app
from tests.conftest import add_user, code_now, sign_in
from tests.softkey import SoftKey, b64u


def alerts(monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "send", lambda settings, title, message, **kw: sent.append((title, message)) or True)
    return sent


def add_passkey(client, settings, code=None):
    key = SoftKey(settings.rp_id, settings.origin)
    r = client.post("/auth/passkeys/register/options", json={"code": code or code_now(1)})
    assert r.status_code == 200, r.text
    body = r.json()
    r = client.post("/auth/passkeys/register", json={"flow": body["flow"], "credential": key.create(body["options"])})
    assert r.status_code == 200, r.text
    return key, r.json()


def passkey_sign_in(client, key, **kw):
    body = client.post("/auth/passkeys/login/options").json()
    return client.post("/auth/passkeys/login", json={"flow": body["flow"], "credential": key.get(body["options"], **kw)})


def fresh_client(settings):
    return TestClient(create_app(settings))


def test_adding_a_passkey_needs_a_session_and_the_current_code(client, settings):
    assert client.post("/auth/passkeys/register/options", json={"code": "123456"}).status_code == 401
    add_user(settings, "ab", "AB")
    assert sign_in(client, "ab").status_code == 200
    r = client.post("/auth/passkeys/register/options", json={"code": "000000" if code_now(1) != "000000" else "111111"})
    assert r.status_code == 401
    assert client.post("/auth/passkeys/register/options", json={"code": code_now()}).status_code == 401  # spent at sign-in
    add_passkey(client, settings)


def test_sign_in_with_a_passkey(client, settings, monkeypatch):
    sent = alerts(monkeypatch)
    add_user(settings, "ab", "AB")
    sign_in(client, "ab")
    key, listed = add_passkey(client, settings)
    assert listed["name"] == "Bitwarden" and listed["account"] == "AB"
    assert [p["id"] for p in client.get("/auth/passkeys").json()["passkeys"]] == [b64u(key.cred_id)]

    with fresh_client(settings) as phone:
        assert phone.get("/auth/me").status_code == 401
        r = passkey_sign_in(phone, key)
        assert r.status_code == 200, r.text
        assert r.json()["user"]["username"] == "ab"
        assert phone.get("/auth/me").status_code == 200
    titles = [t for t, _ in sent]
    assert "AB added a passkey" in titles and titles.count("AB signed in") == 2


def test_bad_passkey_answers_are_refused(client, settings):
    add_user(settings, "ab", "AB")
    sign_in(client, "ab")
    key, _ = add_passkey(client, settings)
    with fresh_client(settings) as phone:
        assert passkey_sign_in(phone, key, origin="https://evil.example").status_code == 401  # a look-alike site
        assert passkey_sign_in(phone, key, verified=False).status_code == 401  # no Face ID / passcode
        assert passkey_sign_in(phone, key, user_handle=b64u(b"someone else")).status_code == 401
        stranger = SoftKey(settings.rp_id, settings.origin)
        stranger.user_handle = key.user_handle
        assert passkey_sign_in(phone, stranger).status_code == 401  # not registered
        # a challenge answers once
        body = phone.post("/auth/passkeys/login/options").json()
        answer = {"flow": body["flow"], "credential": key.get(body["options"])}
        assert phone.post("/auth/passkeys/login", json=answer).status_code == 200
        assert phone.post("/auth/passkeys/login", json=answer).status_code == 401


def test_removed_passkey_no_longer_signs_in(client, settings, monkeypatch):
    sent = alerts(monkeypatch)
    add_user(settings, "ab", "AB")
    sign_in(client, "ab")
    key, listed = add_passkey(client, settings)
    assert client.delete(f"/auth/passkeys/{listed['id']}").status_code == 204
    assert client.get("/auth/passkeys").json()["passkeys"] == []
    assert ("Passkey removed", "AB removed AB's passkey in Bitwarden.") in sent
    with fresh_client(settings) as phone:
        assert passkey_sign_in(phone, key).status_code == 401
