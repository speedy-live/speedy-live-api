import pytest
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


def test_call_invitation_routes_require_customer_auth_and_only_target_verified_customers(monkeypatch):
    class FakeStore:
        def __init__(self, binding):
            pass

        async def first(self, sql, params):
            assert "role='customer'" in sql
            assert "is_verified=1" in sql
            return {"id": params[0]} if params[0] == "verified-customer" else None

    class FakeInvitations:
        def __init__(self, binding):
            pass

        async def create(self, caller_id, callee_id):
            assert caller_id == "caller-customer"
            assert callee_id == "verified-customer"
            return {
                "id": "invite-1", "caller_account_id": caller_id,
                "callee_account_id": callee_id, "status": "pending",
            }

    async def fake_auth(request: Request, credentials=Depends(cloudflare_app.bearer)):
        return (
            {"id": "caller-customer", "email": "caller@example.test", "role": "customer",
             "is_verified": 1, "is_active": 1},
            {"jti": "test-jti", "exp": 2_000_000_000},
        )

    monkeypatch.setattr(cloudflare_app, "D1Store", FakeStore)
    monkeypatch.setattr(cloudflare_app, "D1CallInvitationRepository", FakeInvitations)
    cloudflare_app.app.dependency_overrides[cloudflare_app._account_from_token] = fake_auth
    try:
        client = _client()
        headers = {"Authorization": "Bearer customer-token"}
        own = client.post("/calls/invitations", headers=headers,
                          json={"callee_account_id": "caller-customer"})
        assert own.status_code == 422

        missing = client.post("/calls/invitations", headers=headers,
                              json={"callee_account_id": "unverified-customer"})
        assert missing.status_code == 404

        created = client.post("/calls/invitations", headers=headers,
                              json={"callee_account_id": "verified-customer"})
        assert created.status_code == 201
        payload = created.json()
        assert payload["invitation"]["status"] == "pending"
        assert payload["media_transport_ready"] is False
    finally:
        cloudflare_app.app.dependency_overrides.pop(cloudflare_app._account_from_token, None)


def test_call_invitation_routes_reject_admin_accounts(monkeypatch):
    async def fake_auth(request: Request, credentials=Depends(cloudflare_app.bearer)):
        return (
            {"id": "admin-1", "email": "admin@example.test", "role": "admin",
             "is_verified": 1, "is_active": 1},
            {"jti": "test-jti", "exp": 2_000_000_000},
        )

    cloudflare_app.app.dependency_overrides[cloudflare_app._account_from_token] = fake_auth
    try:
        response = _client().get("/calls/invitations",
                                 headers={"Authorization": "Bearer admin-token"})
        assert response.status_code == 403
    finally:
        cloudflare_app.app.dependency_overrides.pop(cloudflare_app._account_from_token, None)


def test_call_room_ticket_is_account_scoped_and_not_embedded_in_websocket_url(monkeypatch):
    class RoomStore:
        def __init__(self, binding):
            pass

        async def first(self, sql, params):
            assert "caller_account_id=? OR callee_account_id=?" in sql
            assert params[-2:] == ("caller-customer", "caller-customer")
            return {
                "id": params[0], "caller_account_id": "caller-customer",
                "callee_account_id": "callee-customer",
                "expires_at": "2026-11-29T23:59:00+00:00",
            }

    async def fake_auth(request: Request, credentials=Depends(cloudflare_app.bearer)):
        return (
            {"id": "caller-customer", "email": "caller@example.test", "role": "customer",
             "is_verified": 1, "is_active": 1},
            {"jti": "test-jti", "exp": 2_000_000_000},
        )

    monkeypatch.setattr(cloudflare_app, "D1Store", RoomStore)
    monkeypatch.setattr(cloudflare_app, "_issue_call_ticket",
                        lambda account_id, room, env: _async_value("signed-ticket"))
    monkeypatch.setattr(ENV, "CALL_ROOMS", object(), raising=False)
    cloudflare_app.app.dependency_overrides[cloudflare_app._account_from_token] = fake_auth
    try:
        response = _client().get(
            "/calls/rooms/" + "a" * 32 + "/ticket",
            headers={"Authorization": "Bearer customer-token"},
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["ticket"] == "signed-ticket"
        assert payload["websocket_path"] == "/calls/rooms/" + "a" * 32 + "/signal"
        assert "ticket=" not in payload["websocket_path"]
        assert payload["auth_message"] == {"type": "auth", "ticket": "signed-ticket"}
    finally:
        cloudflare_app.app.dependency_overrides.pop(cloudflare_app._account_from_token, None)


async def _async_value(value):
    return value


def test_accept_call_invitation_creates_room_only_when_durable_object_is_bound(monkeypatch):
    class FakeInvitations:
        def __init__(self, binding):
            pass

        async def accept(self, account_id, invitation_id):
            assert account_id == "callee-customer"
            assert invitation_id == "invite-accepted"
            return {"id": "b" * 32, "expires_at": "2026-11-29T23:59:00+00:00"}

    async def fake_auth(request: Request, credentials=Depends(cloudflare_app.bearer)):
        return (
            {"id": "callee-customer", "email": "callee@example.test", "role": "customer",
             "is_verified": 1, "is_active": 1},
            {"jti": "test-jti", "exp": 2_000_000_000},
        )

    monkeypatch.setattr(cloudflare_app, "D1CallInvitationRepository", FakeInvitations)
    monkeypatch.setattr(ENV, "CALL_ROOMS", object(), raising=False)
    cloudflare_app.app.dependency_overrides[cloudflare_app._account_from_token] = fake_auth
    try:
        response = _client().post(
            "/calls/invitations/invite-accepted/accept",
            headers={"Authorization": "Bearer customer-token"},
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "accepted"
        assert payload["room_id"] == "b" * 32
        assert payload["signaling_available"] is True
        assert payload["media_transport_ready"] is False
    finally:
        cloudflare_app.app.dependency_overrides.pop(cloudflare_app._account_from_token, None)


def test_turn_credentials_are_short_lived_account_bound_and_secret_is_not_returned(monkeypatch):
    import base64
    import hashlib
    import hmac

    monkeypatch.setattr(cloudflare_app.time, "time", lambda: 1_700_000_000)
    secret = "turn-shared-secret-value-that-is-at-least-32-bytes"
    env = SimpleNamespace(
        STUN_URLS="stun:stun.example.test:3478",
        TURN_URLS="turn:turn.example.test:3478?transport=udp,turns:turn.example.test:5349",
        TURN_SHARED_SECRET=secret,
        TURN_CREDENTIAL_TTL_SECONDS="600",
    )
    result = cloudflare_app._call_ice_servers("customer-123", env)
    username = "1700000600:customer-123"
    expected = base64.b64encode(
        hmac.new(secret.encode(), username.encode(), hashlib.sha1).digest()
    ).decode()
    assert result["stun_configured"] is True
    assert result["turn_configured"] is True
    assert result["credential_ttl_seconds"] == 600
    assert result["ice_servers"][0] == {"urls": ["stun:stun.example.test:3478"]}
    assert result["ice_servers"][1]["username"] == username
    assert result["ice_servers"][1]["credential"] == expected
    assert secret not in repr(result)


def test_turn_configuration_without_shared_secret_does_not_issue_credentials():
    env = SimpleNamespace(
        STUN_URLS="stun:stun.example.test:3478",
        TURN_URLS="turn:turn.example.test:3478",
        TURN_SHARED_SECRET="",
    )
    result = cloudflare_app._call_ice_servers("customer-123", env)
    assert result["stun_configured"] is True
    assert result["turn_configured"] is False
    assert len(result["ice_servers"]) == 1


def test_turn_credential_ttl_is_bounded():
    from fastapi import HTTPException
    env = SimpleNamespace(
        TURN_URLS="turn:turn.example.test:3478",
        TURN_SHARED_SECRET="turn-shared-secret-value-that-is-at-least-32-bytes",
        TURN_CREDENTIAL_TTL_SECONDS="10",
    )
    with pytest.raises(HTTPException) as error:
        cloudflare_app._call_ice_servers("customer-123", env)
    assert error.value.status_code == 500


def test_admin_processing_summary_is_aggregated_and_never_exposes_customer_rows(monkeypatch):
    class ProcessingStats:
        async def all(self, sql, params=()):
            assert "GROUP BY status,mode" in sql
            return [
                {"status": "queued", "mode": "photo", "count": 2},
                {"status": "processing", "mode": "face", "count": 1},
                {"status": "completed", "mode": "photo", "count": 4},
                {"status": "failed", "mode": "full", "count": 1},
            ]

    monkeypatch.setattr(cloudflare_app, "D1Store", lambda binding: ProcessingStats())

    async def fake_auth(request: Request, credentials=Depends(cloudflare_app.bearer)):
        return (
            {
                "id": "admin-1", "email": "admin@example.test", "role": "admin",
                "is_verified": 1, "is_active": 1,
            },
            {"jti": "test-jti", "exp": 2_000_000_000},
        )

    cloudflare_app.app.dependency_overrides[cloudflare_app._account_from_token] = fake_auth
    try:
        response = _client().get(
            "/admin/processing/summary",
            headers={"Authorization": "Bearer admin-token"},
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["total"] == 8
        assert payload["by_status"] == {
            "queued": 2, "processing": 1, "completed": 4, "failed": 1, "cancelled": 0,
        }
        assert payload["by_mode"] == {
            "photo": 6, "face": 1, "body": 0, "movement": 0, "full": 1,
        }
        assert "customer_id" not in payload
        assert "media_id" not in payload
    finally:
        cloudflare_app.app.dependency_overrides.pop(cloudflare_app._account_from_token, None)
