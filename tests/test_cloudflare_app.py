from types import SimpleNamespace

from fastapi.testclient import TestClient

from app import cloudflare_app


class EmptyD1:
    def prepare(self, sql):
        raise AssertionError("This request must not access D1 before email is configured")


class EmptyR2:
    pass


def _client(monkeypatch):
    env = SimpleNamespace(DB=EmptyD1(), MEDIA=EmptyR2())
    original = cloudflare_app.app.middleware_stack
    cloudflare_app.app.middleware_stack = None

    @cloudflare_app.app.middleware("http")
    async def inject_env(request, call_next):
        request.scope["env"] = env
        return await call_next(request)

    client = TestClient(cloudflare_app.app)
    return client


def test_cloudflare_ready_reports_unqualified_engine_and_missing_email():
    client = _client(None)
    response = client.get("/ready")
    assert response.status_code == 200
    payload = response.json()
    assert payload["d1_configured"] is True
    assert payload["r2_configured"] is True
    assert payload["email_configured"] is False
    assert payload["animation_engine"]["available"] is False


def test_cloudflare_registration_does_not_create_orphan_account_without_email():
    client = _client(None)
    response = client.post("/auth/register", json={
        "email": "person@example.com", "password": "a-long-password-123"
    })
    assert response.status_code == 503
    assert "Email verification delivery" in response.json()["detail"]


def test_cloudflare_login_requires_valid_payload_and_email_verification():
    client = _client(None)
    response = client.post("/auth/login", json={
        "email": "not-an-email", "password": "password"
    })
    assert response.status_code == 422
