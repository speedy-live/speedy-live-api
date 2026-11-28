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


class EmptyKV:
    pass


ENV = SimpleNamespace(
    DB=EmptyD1(),
    MEDIA_KV=EmptyKV(),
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
    assert payload["kv_media_configured"] is True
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


def test_transactional_email_local_fallback_posts_verification_message(monkeypatch):
    from app import cloudflare_email

    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

    class FakeClient:
        def __init__(self, timeout):
            captured["timeout"] = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return False

        async def post(self, endpoint, json, headers):
            captured.update(endpoint=endpoint, json=json, headers=headers)
            return FakeResponse()

    monkeypatch.setattr(cloudflare_email.httpx, "AsyncClient", FakeClient)
    env = SimpleNamespace(
        EMAIL_API_URL="https://mail.example.test/send",
        EMAIL_API_KEY="test-key",
        EMAIL_FROM="SPEEDY LIVE <noreply@example.test>",
    )

    import asyncio
    asyncio.run(
        cloudflare_email.send_verification_email(
            env, "customer@example.test", "one-time-token"
        )
    )

    assert captured["endpoint"] == "https://mail.example.test/send"
    assert captured["json"]["to"] == ["customer@example.test"]
    assert "one-time-token" in captured["json"]["text"]
    assert captured["headers"]["Authorization"] == "Bearer test-key"
    assert captured["timeout"] == 12.0


def test_transactional_email_worker_path_uses_platform_fetch(monkeypatch):
    import asyncio
    import json
    import sys
    from types import ModuleType, SimpleNamespace
    from app import cloudflare_email

    captured = {}

    class FakeObject:
        @staticmethod
        def new():
            return SimpleNamespace()

    class FakeHeaders:
        def __init__(self):
            self.values = {}

        @classmethod
        def new(cls):
            return cls()

        def set(self, name, value):
            self.values[name.lower()] = value

        def get(self, name):
            return self.values.get(name.lower())

    async def fake_fetch(endpoint, options):
        captured["endpoint"] = endpoint
        captured["method"] = options.method
        captured["authorization"] = options.headers.get("Authorization")
        captured["content_type"] = options.headers.get("Content-Type")
        captured["body"] = json.loads(options.body)
        return SimpleNamespace(ok=True, status=202)

    js_module = ModuleType("js")
    js_module.Object = FakeObject
    js_module.Headers = FakeHeaders
    js_module.fetch = fake_fetch
    monkeypatch.setitem(sys.modules, "js", js_module)

    env = SimpleNamespace(
        EMAIL_API_URL="https://mail.example.test/send",
        EMAIL_API_KEY="worker-test-key",
        EMAIL_FROM="SPEEDY LIVE <noreply@example.test>",
    )
    asyncio.run(
        cloudflare_email.send_verification_email(
            env, "customer@example.test", "worker-token"
        )
    )

    assert captured["endpoint"] == "https://mail.example.test/send"
    assert captured["method"] == "POST"
    assert captured["authorization"] == "Bearer worker-test-key"
    assert captured["content_type"] == "application/json"
    assert captured["body"]["to"] == ["customer@example.test"]
    assert "worker-token" in captured["body"]["text"]
