import pytest

from app.engine import service_client
from app.engine.runtime import UnavailableSwapEngine


class FakeResponse:
    status_code = 200

    def json(self):
        return {
            "engine": "SPEEDY LIVE GPU",
            "available": True,
            "qualified_modes": ["photo", "unknown", "face"],
            "model_name": "qualified-test-model",
            "model_version": "v1",
            "reason": "Ready",
        }


class FakeClient:
    def __init__(self, *args, **kwargs):
        self.request = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def get(self, url, headers):
        self.request = (url, headers)
        return FakeResponse()


@pytest.mark.asyncio
async def test_gpu_capabilities_require_https_secret_and_model_identity(monkeypatch):
    monkeypatch.setattr(service_client.httpx, "AsyncClient", FakeClient)
    capability = await service_client.get_engine_capability(
        type("Env", (), {
            "ENGINE_BASE_URL": "https://gpu.internal.example",
            "ENGINE_SERVICE_TOKEN": "s" * 40,
        })()
    )
    assert capability.available is True
    assert capability.qualified is True
    assert capability.supported_modes == ("photo", "face")
    assert capability.planned_modes == ("body", "movement", "full")


@pytest.mark.asyncio
async def test_gpu_capabilities_fail_closed_without_private_https_configuration(monkeypatch):
    async def forbidden(*args, **kwargs):
        raise AssertionError("HTTP must not be attempted without a private HTTPS endpoint")
    monkeypatch.setattr(service_client.httpx, "AsyncClient", forbidden)
    capability = await service_client.get_engine_capability(
        type("Env", (), {"ENGINE_BASE_URL": "http://unsafe.example", "ENGINE_SERVICE_TOKEN": "x" * 40})()
    )
    assert capability.available is False
    assert capability.qualified is False
    assert capability.status == "foundation_only"


@pytest.mark.asyncio
async def test_gpu_capabilities_fail_closed_when_model_version_missing(monkeypatch):
    class MissingVersion(FakeResponse):
        def json(self):
            result = super().json()
            result["model_version"] = None
            return result
    class Client(FakeClient):
        async def get(self, url, headers):
            return MissingVersion()
    monkeypatch.setattr(service_client.httpx, "AsyncClient", Client)
    capability = await service_client.get_engine_capability(
        type("Env", (), {"ENGINE_BASE_URL": "https://gpu.example", "ENGINE_SERVICE_TOKEN": "s" * 40})()
    )
    assert capability.available is False
    assert capability.supported_modes == ()
