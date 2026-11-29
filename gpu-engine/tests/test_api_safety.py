import pytest
from fastapi import HTTPException

from app import main
from app.adapter import MODES, UnavailableAdapter


@pytest.mark.asyncio
async def test_default_adapter_never_claims_inference_readiness():
    adapter = UnavailableAdapter()
    status = await adapter.status()

    assert status.loaded is False
    assert status.qualified_modes == ()
    assert status.model_name is None
    assert status.model_version is None
    with pytest.raises(RuntimeError, match="no qualified model"):
        await adapter.infer(mode="face", source=b"source", identity=b"identity")


@pytest.mark.asyncio
async def test_ready_and_capabilities_report_foundation_only():
    ready = await main.ready(True)
    capabilities = await main.capabilities(True)

    assert ready["ready"] is False
    assert ready["status"] == "foundation_only"
    assert ready["qualified_modes"] == []
    assert capabilities["available"] is False
    assert capabilities["qualified_modes"] == []
    assert capabilities["planned_modes"] == list(MODES)


@pytest.mark.asyncio
async def test_inference_rejects_unqualified_mode_before_reading_uploads():
    with pytest.raises(HTTPException) as error:
        await main.inference(mode="face", source=None, identity=None, _auth=True)

    assert error.value.status_code == 503


@pytest.mark.asyncio
async def test_inference_rejects_unknown_mode():
    with pytest.raises(HTTPException) as error:
        await main.inference(mode="unknown", source=None, identity=None, _auth=True)

    assert error.value.status_code == 422


def test_service_token_fails_closed_when_missing(monkeypatch):
    monkeypatch.delenv("SPEEDY_ENGINE_SERVICE_TOKEN", raising=False)

    with pytest.raises(HTTPException) as error:
        main.require_service_token("Bearer " + "x" * 40)

    assert error.value.status_code == 503


def test_service_token_rejects_wrong_secret(monkeypatch):
    monkeypatch.setenv("SPEEDY_ENGINE_SERVICE_TOKEN", "s" * 40)

    with pytest.raises(HTTPException) as error:
        main.require_service_token("Bearer " + "x" * 40)

    assert error.value.status_code == 401


def test_service_token_accepts_configured_secret(monkeypatch):
    secret = "s" * 40
    monkeypatch.setenv("SPEEDY_ENGINE_SERVICE_TOKEN", secret)

    assert main.require_service_token("Bearer " + secret) is True


def test_health_is_public_but_internal_routes_require_auth(monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("SPEEDY_ENGINE_SERVICE_TOKEN", "s" * 40)
    client = TestClient(main.app)

    health = client.get("/health")
    ready = client.get("/ready")
    capabilities = client.get("/v1/capabilities")

    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert ready.status_code == 401
    assert capabilities.status_code == 401


def test_internal_routes_accept_only_the_configured_bearer_token(monkeypatch):
    from fastapi.testclient import TestClient

    secret = "s" * 40
    monkeypatch.setenv("SPEEDY_ENGINE_SERVICE_TOKEN", secret)
    client = TestClient(main.app)

    response = client.get(
        "/v1/capabilities",
        headers={"Authorization": "Bearer " + secret},
    )

    assert response.status_code == 200
    assert response.json()["available"] is False
    assert response.json()["qualified_modes"] == []
