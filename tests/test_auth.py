import pytest
from fastapi.testclient import TestClient

from app import account_store
from app import security
from app import main


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(account_store, "DATABASE_PATH", str(tmp_path / "test.sqlite3"))
    monkeypatch.setattr(security, "required_secret", lambda: "test-secret-value-that-is-long-enough-123456")
    sent = {}
    def fake_send(email, token):
        sent["email"] = email
        sent["token"] = token
    monkeypatch.setattr(main, "send_verification_email", fake_send)
    with TestClient(main.app) as test_client:
        yield test_client, sent


def test_registration_verification_login_and_customer_cannot_access_admin(client):
    http, sent = client
    response = http.post("/auth/register", json={
        "email": "customer@example.com", "password": "a-very-long-password"
    })
    assert response.status_code == 202
    assert sent["email"] == "customer@example.com"

    verified = http.post("/auth/verify-email", json={"token": sent["token"]})
    assert verified.status_code == 200

    login = http.post("/auth/login", json={
        "email": "customer@example.com", "password": "a-very-long-password"
    })
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    assert http.get("/auth/me", headers=headers).status_code == 200
    assert http.get("/admin/auth/me", headers=headers).status_code == 403

    logout = http.post("/auth/logout", headers=headers)
    assert logout.status_code == 200
    assert http.get("/auth/me", headers=headers).status_code == 401


def test_unverified_customer_cannot_login(client):
    http, _ = client
    http.post("/auth/register", json={
        "email": "waiting@example.com", "password": "a-very-long-password"
    })
    response = http.post("/auth/login", json={
        "email": "waiting@example.com", "password": "a-very-long-password"
    })
    assert response.status_code == 403


def test_expired_or_unknown_verification_token_is_rejected(client):
    http, _ = client
    response = http.post("/auth/verify-email", json={"token": "x" * 40})
    assert response.status_code == 400


def test_admin_route_requires_authentication(client):
    http, _ = client
    assert http.get("/admin/auth/me").status_code == 401


def test_repeated_bad_passwords_are_throttled(client):
    http, _ = client
    for _ in range(5):
        response = http.post("/auth/login", json={
            "email": "nobody@example.com", "password": "wrong-password"
        })
        assert response.status_code == 401
    blocked = http.post("/auth/login", json={
        "email": "nobody@example.com", "password": "wrong-password"
    })
    assert blocked.status_code == 429


def test_trusted_admin_can_access_admin_identity_but_not_customer_identity(client):
    http, _ = client
    account = account_store.create_trusted_admin("operator@example.com", "a-very-long-password")
    with account_store.connect() as db:
        db.execute("UPDATE accounts SET is_verified=1 WHERE id=?", (account["id"],))
    login = http.post("/auth/login", json={
        "email": "operator@example.com", "password": "a-very-long-password"
    })
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert http.get("/admin/auth/me", headers=headers).status_code == 200
    assert http.get("/auth/me", headers=headers).status_code == 403


def test_verification_resend_is_throttled(client):
    http, sent = client
    http.post("/auth/register", json={
        "email": "resend@example.com", "password": "a-very-long-password"
    })
    first_token = sent["token"]
    first = http.post("/auth/resend-verification", json={
        "email": "resend@example.com", "password": "a-very-long-password"
    })
    assert first.status_code == 200
    resent_token = sent["token"]
    assert resent_token != first_token

    # Immediate repeated request is deliberately generic and sends no new email.
    second = http.post("/auth/resend-verification", json={
        "email": "resend@example.com", "password": "a-very-long-password"
    })
    assert second.status_code == 200
    assert sent["token"] == resent_token


def test_verification_resend_bad_passwords_are_throttled(client):
    http, sent = client
    http.post("/auth/register", json={
        "email": "resend-lock@example.com", "password": "a-very-long-password"
    })
    original_token = sent["token"]
    for _ in range(5):
        response = http.post("/auth/resend-verification", json={
            "email": "resend-lock@example.com", "password": "incorrect-password"
        })
        assert response.status_code == 200
    # Correct credentials are still held by the cooldown after repeated failures.
    http.post("/auth/resend-verification", json={
        "email": "resend-lock@example.com", "password": "a-very-long-password"
    })
    assert sent["token"] == original_token
