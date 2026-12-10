from datetime import timedelta

from fastapi.testclient import TestClient

from app import auth, db, security
from app.config import Settings
from app.main import create_app
from tests.conftest import PASSWORD, SECRET, add_user, code_now, sign_in


def test_health_needs_no_login(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_everything_else_needs_login(client):
    assert client.get("/auth/me").status_code == 401
    assert client.get("/events", params={"start": "2027-03-01T00:00:00Z"}).status_code == 401
    r = client.put(
        "/events/7c9e6679-7425-40de-944b-e07fc1f90ae7",
        json={"kind": "diaper", "start_at": "2027-03-01T00:00:00Z", "details": {"wet": True}},
    )
    assert r.status_code == 401


def test_no_sign_up_and_no_docs(client):
    assert client.post("/auth/register", json={}).status_code in (404, 405)
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_sign_in_and_out(client, settings):
    add_user(settings, "sam", "Sam")
    r = sign_in(client, "SAM ")  # case and spaces don't matter
    assert r.status_code == 200
    assert r.json()["user"] == {"id": 1, "username": "sam", "name": "Sam"}
    assert client.get("/auth/me").json()["user"]["name"] == "Sam"

    assert client.post("/auth/logout").status_code == 204
    assert client.get("/auth/me").status_code == 401


def test_wrong_password_and_unknown_user_look_the_same(client, settings):
    add_user(settings, "sam", "Sam")
    wrong = sign_in(client, "sam", password="nope")
    unknown = sign_in(client, "nobody", password="nope")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_session_cookie_flags_in_production(tmp_path):
    settings = Settings(db_path=tmp_path / "prod.db", cookie_secure=True)
    with TestClient(create_app(settings), base_url="https://testserver") as c:
        add_user(settings, "sam", "Sam")
        r = sign_in(c, "sam")
        cookie = r.headers["set-cookie"]
        assert cookie.startswith("__Host-babylog=")
        for flag in ("HttpOnly", "Secure", "SameSite=strict", "Path=/", "Max-Age="):
            assert flag in cookie
        assert "Domain" not in cookie
        assert c.get("/auth/me").status_code == 200


def test_database_keeps_only_a_hash_of_the_session_token(signed_in, settings):
    token = signed_in.cookies.get("babylog")
    conn = db.connect(settings.db_path)
    stored = conn.execute("SELECT token_hash FROM sessions").fetchone()["token_hash"]
    conn.close()
    assert token and stored != token and len(stored) == 64


def test_repeated_failures_are_throttled(client, settings):
    add_user(settings, "sam", "Sam")
    for _ in range(auth.FAILURES_ALLOWED):
        assert sign_in(client, "sam", password="guess").status_code == 401
    r = sign_in(client, "sam")
    assert r.status_code == 429  # even the right password waits
    assert int(r.headers["retry-after"]) > 0


def test_idle_session_expires(signed_in, settings):
    conn = db.connect(settings.db_path)
    long_ago = db.to_text(db.utc_now() - timedelta(days=settings.session_idle_days + 1))
    with conn:
        conn.execute("UPDATE sessions SET last_seen_at = ?", (long_ago,))
    conn.close()
    assert signed_in.get("/auth/me").status_code == 401


def test_active_session_is_renewed(signed_in, settings):
    conn = db.connect(settings.db_path)
    yesterday = db.to_text(db.utc_now() - timedelta(days=1))
    with conn:
        conn.execute("UPDATE sessions SET last_seen_at = ?", (yesterday,))
    r = signed_in.get("/auth/me")
    assert r.status_code == 200
    assert "babylog=" in r.headers.get("set-cookie", "")  # the cookie's expiry moves out again
    assert conn.execute("SELECT last_seen_at FROM sessions").fetchone()[0] > yesterday
    conn.close()


def test_cross_site_writes_are_refused(signed_in):
    body = {"kind": "diaper", "start_at": "2026-12-01T00:00:00Z", "details": {"wet": True}}
    url = "/events/7c9e6679-7425-40de-944b-e07fc1f90ae7"
    assert signed_in.put(url, json=body, headers={"Origin": "https://evil.example"}).status_code == 403
    assert signed_in.put(url, json=body, headers={"Origin": "http://testserver"}).status_code == 200


def test_api_responses_are_not_cached(signed_in):
    assert signed_in.get("/auth/me").headers["cache-control"] == "no-store"


def test_totp_matches_rfc_6238():
    # RFC 6238 appendix B, SHA-1, seed "12345678901234567890", last 6 of the 8-digit values
    import base64

    secret = base64.b32encode(b"12345678901234567890").decode()
    for t, expected in ((59, "287082"), (1111111109, "081804"), (1234567890, "005924"), (2000000000, "279037")):
        assert security.totp_code(secret, t // 30) == expected


def test_sign_in_needs_the_current_code(client, settings):
    add_user(settings, "sam", "Sam")
    assert sign_in(client, "sam", code="").status_code == 401
    assert sign_in(client, "sam", code="000000" if code_now() != "000000" else "111111").status_code == 401
    assert sign_in(client, "sam", code=code_now(-5)).status_code == 401  # 2.5 minutes old
    assert sign_in(client, "sam", code=code_now(-1)).status_code == 200  # 30 s of drift is fine


def test_a_code_works_once(client, settings):
    add_user(settings, "sam", "Sam")
    code = code_now()
    assert sign_in(client, "sam", code=code).status_code == 200
    r = sign_in(client, "sam", code=code)  # someone who saw it over a shoulder
    assert r.status_code == 401
    assert sign_in(client, "sam", code=code_now(-1)).status_code == 401  # older ones are spent too


def test_account_without_two_step_cannot_sign_in(client, settings):
    add_user(settings, "sam", "Sam", secret=None)
    r = sign_in(client, "sam")
    assert r.status_code == 401 and r.json()["detail"] == auth.REFUSED


def test_wrong_password_with_right_code_is_refused_the_same_way(client, settings):
    add_user(settings, "sam", "Sam")
    assert sign_in(client, "sam", password="nope").json()["detail"] == auth.REFUSED


def test_devices_list_and_sign_out_another(client, settings):
    from fastapi.testclient import TestClient as TC

    add_user(settings, "sam", "Sam")
    add_user(settings, "alex", "Alex", secret="KRSXG5CTMVRXEZLUKRSXG5CTMVRXEZLU")
    phone_a = client
    assert sign_in(phone_a, "sam").status_code == 200
    phone_b = TC(phone_a.app)
    r = phone_b.post("/auth/login", json={"username": "alex", "password": PASSWORD,
                                          "code": security.totp_code("KRSXG5CTMVRXEZLUKRSXG5CTMVRXEZLU", int(__import__("time").time() // 30))},
                     headers={"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148"})
    assert r.status_code == 200

    sessions = phone_a.get("/auth/sessions").json()["sessions"]
    assert len(sessions) == 2
    mine = [s for s in sessions if s["current"]]
    other = [s for s in sessions if not s["current"]][0]
    assert len(mine) == 1 and other["name"] == "Alex" and other["device"] == "iPhone, home-screen app"
    assert len(other["id"]) == 16

    assert phone_a.delete(f"/auth/sessions/{other['id']}").status_code == 204
    assert phone_b.get("/auth/me").status_code == 401
    assert phone_a.get("/auth/me").status_code == 200
    assert phone_a.delete("/auth/sessions/not-hex").status_code == 422


def test_device_names():
    assert auth.device_name("Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36") == "Android, Chrome"
    assert auth.device_name("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1") == "iPhone, Safari"
    assert auth.device_name("") == "Unknown device"


def test_art_is_only_for_signed_in_phones(tmp_path):
    from app.config import Settings as S

    art_dir = tmp_path / "art"
    art_dir.mkdir()
    (art_dir / "hero.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")
    (art_dir / "notes.txt").write_text("not a slot")
    settings = S(db_path=tmp_path / "a.db", art_dir=art_dir, cookie_secure=False)
    with TestClient(create_app(settings)) as c:
        assert c.get("/art").status_code == 401
        assert c.get("/art/hero").status_code == 401
        add_user(settings, "sam", "Sam")
        assert sign_in(c, "sam").status_code == 200
        listing = c.get("/art").json()
        assert list(listing) == ["hero"] and listing["hero"].startswith("/api/art/hero?v=")
        r = c.get("/art/hero")
        assert r.status_code == 200 and r.headers["content-type"] == "image/png"
        assert r.headers["cache-control"] == "private, max-age=604800"
        assert c.get("/art/feed").status_code == 404
        assert c.get("/art/notes").status_code == 422
        assert c.get("/art/..%2Fa.db").status_code in (404, 422)
