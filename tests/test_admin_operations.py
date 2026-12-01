from types import SimpleNamespace

import pytest
from fastapi import HTTPException, Request

from app import cloudflare_app


def make_request():
    scope = {
        "type": "http", "method": "GET", "path": "/",
        "headers": [], "query_string": b"", "server": ("test", 80),
        "client": ("test", 80), "scheme": "https", "http_version": "1.1",
        "env": SimpleNamespace(DB=object()),
    }
    return Request(scope)


ADMIN = {"id": "admin-1", "email": "admin@example.test", "role": "admin"}


@pytest.mark.asyncio
async def test_admin_customer_list_is_paginated_and_never_returns_private_fields(monkeypatch):
    class FakeStore:
        def __init__(self, binding):
            pass

        async def first(self, sql, params=()):
            assert "COUNT(*)" in sql
            assert "role='customer'" in sql
            assert params == ("alice",)
            return {"total": 1}

        async def all(self, sql, params=()):
            assert "password_hash" not in sql
            assert "storage_key" not in sql
            assert params == ("alice", 25, 0)
            return [{
                "id": "customer-1", "email": "alice@example.test",
                "is_verified": 1, "is_active": 1, "created_at": "2026-01-01T00:00:00Z",
            }]

    monkeypatch.setattr(cloudflare_app, "D1Store", FakeStore)
    result = await cloudflare_app.admin_list_customers(
        make_request(), q="Alice", limit=25, offset=0, account=ADMIN
    )
    assert result["total"] == 1
    assert result["items"][0]["email"] == "alice@example.test"
    assert result["items"][0]["is_active"] is True
    assert "password_hash" not in result["items"][0]


@pytest.mark.asyncio
async def test_admin_customer_status_requires_boolean_and_records_audit(monkeypatch):
    captured = {}

    class FakeStore:
        def __init__(self, binding):
            pass

        async def batch(self, statements):
            captured["statements"] = statements
            return [{"changes": 1}, {"changes": 1}]

    monkeypatch.setattr(cloudflare_app, "D1Store", FakeStore)
    with pytest.raises(HTTPException) as error:
        await cloudflare_app.admin_set_customer_status(
            "customer-1", {"is_active": "false"}, make_request(), account=ADMIN
        )
    assert error.value.status_code == 422

    result = await cloudflare_app.admin_set_customer_status(
        "customer-1", {"is_active": False}, make_request(), account=ADMIN
    )
    assert result == {"customer_id": "customer-1", "is_active": False, "changed": True}
    assert len(captured["statements"]) == 2
    assert "admin_audit_events" in captured["statements"][1][0]
    assert "customer_suspended" in captured["statements"][1][0] or captured["statements"][1][1][2] == "customer_suspended"


@pytest.mark.asyncio
async def test_admin_audit_list_parses_details_and_bounds_page_size(monkeypatch):
    class FakeStore:
        def __init__(self, binding):
            pass

        async def first(self, sql, params=()):
            return {"total": 1}

        async def all(self, sql, params=()):
            assert params == (100, 0)
            return [{
                "id": "event-1", "actor_account_id": "admin-1",
                "actor_email": "admin@example.test", "action": "customer_suspended",
                "target_type": "customer", "target_id": "customer-1",
                "details_json": '{"is_active":false}', "created_at": "2026-01-01T00:00:00Z",
            }]

    monkeypatch.setattr(cloudflare_app, "D1Store", FakeStore)
    result = await cloudflare_app.admin_list_audit_events(
        make_request(), limit=500, offset=-20, account=ADMIN
    )
    assert result["limit"] == 100
    assert result["offset"] == 0
    assert result["items"][0]["details"] == {"is_active": False}

@pytest.mark.asyncio
async def test_admin_processing_jobs_returns_only_privacy_minimal_job_fields(monkeypatch):
    class FakeStore:
        def __init__(self, binding):
            pass

        async def first(self, sql, params=()):
            assert "COUNT(*)" in sql
            assert params == ("failed",)
            return {"total": 1}

        async def all(self, sql, params=()):
            assert "source_media_id" not in sql
            assert "identity_id" not in sql
            assert "result_storage_key" not in sql
            assert params == ("failed", 25, 0)
            return [{
                "id": "job-1", "mode": "photo", "status": "failed",
                "progress": 15, "stage": "inference", "error_code": "inference_failed",
                "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:01:00Z",
                "started_at": "2026-01-01T00:00:30Z", "completed_at": None,
                "customer_email": "alice@example.test",
            }]

    monkeypatch.setattr(cloudflare_app, "D1Store", FakeStore)
    result = await cloudflare_app.admin_processing_jobs(
        make_request(), limit=25, offset=0, status="failed", account=ADMIN
    )
    assert result["total"] == 1
    assert result["items"][0]["id"] == "job-1"
    assert result["items"][0]["customer_email"] == "alice@example.test"
    assert "source_media_id" not in result["items"][0]
    assert "identity_id" not in result["items"][0]


@pytest.mark.asyncio
async def test_admin_processing_jobs_rejects_invalid_filter_and_pagination():
    with pytest.raises(HTTPException) as bad_status:
        await cloudflare_app.admin_processing_jobs(
            make_request(), status="pending", account=ADMIN
        )
    assert bad_status.value.status_code == 422
    with pytest.raises(HTTPException) as bad_limit:
        await cloudflare_app.admin_processing_jobs(
            make_request(), limit=101, account=ADMIN
        )
    assert bad_limit.value.status_code == 422
