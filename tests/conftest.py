import pytest
from fastapi.testclient import TestClient

from app import db, security
from app.config import Settings
from app.main import create_app

PASSWORD = "correct horse battery staple"
SECRET = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"


def code_now(offset_steps=0):
    import time

    return security.totp_code(SECRET, int(time.time() // 30) + offset_steps)


@pytest.fixture
def settings(tmp_path):
    return Settings(db_path=tmp_path / "test.db", cookie_secure=False)


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as c:  # `with` runs startup, which creates the database
        yield c


def add_user(settings, username, name, password=PASSWORD, secret=SECRET):
    conn = db.connect(settings.db_path)
    with conn:
        conn.execute(
            "INSERT INTO users (username, display_name, password_hash, totp_secret, created_at) VALUES (?, ?, ?, ?, ?)",
            # a cheap hash keeps the tests fast; real accounts use the full-cost default
            (username, name, security.hash_password(password, n=2**10, p=1), secret, db.to_text(db.utc_now())),
        )
    conn.close()


def sign_in(client, username, password=PASSWORD, code=None):
    """Sign in with a code nobody has used yet (each account gets the current step at most once)."""
    return client.post("/auth/login", json={"username": username, "password": password, "code": code if code is not None else code_now()})


@pytest.fixture
def signed_in(client, settings):
    add_user(settings, "sam", "Sam")
    r = sign_in(client, "sam")
    assert r.status_code == 200, r.text
    return client
