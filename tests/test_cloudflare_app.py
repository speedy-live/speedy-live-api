from types import SimpleNamespace

from fastapi import Depends, Request
from fastapi.testclient import TestClient

from app import cloudflare_app


class ReadyStatement:
    async def first(self):
        return {"ready": 1}


class EmptyD1:
    def prepare(self, sql):
        assert sql == "SELECT 1 AS ready"
        return ReadyStatement()


class EmptyR2:
    pass


ENV = SimpleNamespace(
    DB=EmptyD1(),
    MEDIA=EmptyR2(),
    ALLOWED_ORIGINS="https://speedy-live-website-staging.pages.dev,https://speedy-live-admin-staging.pages.dev",
)


@cloudflare_app.app.middleware("http")
async def inject_test_env(request, call_next):
    request.scope["env"] = ENV
    return await call_next(request)


def _client():
    return TestClient(cloudflare_app.app)


def test_cloudflare_ready_reports_unqualified_engine_and_missing_email():
    response = _client().get("/ready")
    assert response.status_code == 200
    payload = response.json()
    assert payload["d1_configured"] is True
    assert payload["d1_query_ok"] is True
    assert payload["r2_configured"] is True
    assert payload["email_configured"] is False
    assert payload["animation_engine"]["available"] is False


def test_cloudflare_registration_does_not_create_orphan_account_without_email():
    response = _client().post("/auth/register", json={
        "email": "person@example.com", "password": "a-long-password-123"
    })
    assert response.status_code == 503
    assert "Email verification delivery" in response.json()["detail"]


def test_cloudflare_login_rejects_invalid_email_before_database_access():
    response = _client().post("/auth/login", json={
        "email": "not-an-email", "password": "password"
    })
    assert response.status_code == 422


def test_cloudflare_cors_allows_only_configured_staging_origins():
    allowed = _client().options(
        "/auth/login",
        headers={
            "Origin": "https://speedy-live-website-staging.pages.dev",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert allowed.status_code == 204
    assert allowed.headers["access-control-allow-origin"] == "https://speedy-live-website-staging.pages.dev"
    assert allowed.headers["access-control-allow-credentials"] == "true"

    denied = _client().options(
        "/auth/login",
        headers={
            "Origin": "https://attacker.example",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert denied.status_code == 403


def test_worker_api_enforces_customer_and_admin_roles(monkeypatch):
    async def fake_auth(request: Request, credentials=Depends(cloudflare_app.bearer)):
        role = "admin" if credentials and credentials.credentials == "admin-token" else "customer"
        return (
            {
                "id": f"{role}-1",
                "email": f"{role}@example.test",
                "role": role,
                "is_verified": 1,
                "is_active": 1,
            },
            {"jti": "test-jti", "exp": 2_000_000_000},
        )

    cloudflare_app.app.dependency_overrides[cloudflare_app._account_from_token] = fake_auth
    try:
        client = _client()
        customer_headers = {"Authorization": "Bearer customer-token"}
        admin_headers = {"Authorization": "Bearer admin-token"}

        assert client.get("/auth/me", headers=customer_headers).status_code == 200
        assert client.get("/admin/auth/me", headers=customer_headers).status_code == 403
        assert client.get("/auth/me", headers=admin_headers).status_code == 403
        assert client.get("/admin/auth/me", headers=admin_headers).status_code == 200
    finally:
        cloudflare_app.app.dependency_overrides.pop(cloudflare_app._account_from_token, None)
