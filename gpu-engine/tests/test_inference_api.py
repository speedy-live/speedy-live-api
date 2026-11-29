import io

from fastapi.testclient import TestClient
from PIL import Image

from app import main
from app.adapter import AdapterStatus


def png_bytes():
    output = io.BytesIO()
    Image.new("RGB", (16, 16), "white").save(output, format="PNG")
    return output.getvalue()


class QualifiedTestAdapter:
    def __init__(self, output=None):
        self.output = output if output is not None else png_bytes()
        self.called = False

    async def status(self):
        return AdapterStatus(
            loaded=True,
            qualified_modes=("photo",),
            model_name="test-only",
            model_version="unit-test",
            reason="Test adapter; never used for customer workloads.",
        )

    async def infer(self, *, mode, source, identity):
        self.called = True
        assert mode == "photo"
        assert source and identity
        return self.output


def client(monkeypatch):
    monkeypatch.setenv("SPEEDY_ENGINE_SERVICE_TOKEN", "t" * 48)
    return TestClient(main.app)


def test_health_is_public_liveness_only(monkeypatch):
    response = TestClient(main.app).get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_readiness_requires_internal_service_token(monkeypatch):
    monkeypatch.delenv("SPEEDY_ENGINE_SERVICE_TOKEN", raising=False)
    response = TestClient(main.app).get("/ready")
    assert response.status_code == 503


def test_default_engine_reports_not_ready(monkeypatch):
    response = client(monkeypatch).get("/ready", headers={"Authorization": "Bearer " + "t" * 48})
    assert response.status_code == 200
    assert response.json()["ready"] is False
    assert response.json()["status"] == "foundation_only"


def test_inference_rejects_invalid_image_bytes_before_adapter(monkeypatch):
    adapter = QualifiedTestAdapter()
    monkeypatch.setattr(main, "adapter", adapter)
    response = client(monkeypatch).post(
        "/v1/inference?mode=photo",
        headers={"Authorization": "Bearer " + "t" * 48},
        files={
            "source": ("source.png", b"not-a-png", "image/png"),
            "identity": ("identity.png", png_bytes(), "image/png"),
        },
    )
    assert response.status_code == 415
    assert adapter.called is False


def test_inference_rejects_invalid_model_output(monkeypatch):
    adapter = QualifiedTestAdapter(output=b"not-a-real-png")
    monkeypatch.setattr(main, "adapter", adapter)
    response = client(monkeypatch).post(
        "/v1/inference?mode=photo",
        headers={"Authorization": "Bearer " + "t" * 48},
        files={
            "source": ("source.png", png_bytes(), "image/png"),
            "identity": ("identity.png", png_bytes(), "image/png"),
        },
    )
    assert response.status_code == 502
    assert adapter.called is True


def test_inference_returns_only_validated_image_output(monkeypatch):
    expected = png_bytes()
    adapter = QualifiedTestAdapter(output=expected)
    monkeypatch.setattr(main, "adapter", adapter)
    response = client(monkeypatch).post(
        "/v1/inference?mode=photo",
        headers={"Authorization": "Bearer " + "t" * 48},
        files={
            "source": ("source.png", png_bytes(), "image/png"),
            "identity": ("identity.png", png_bytes(), "image/png"),
        },
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == "no-store"
    assert response.content == expected

def test_readiness_rejects_wrong_internal_service_token(monkeypatch):
    client(monkeypatch)
    response = TestClient(main.app).get("/ready", headers={"Authorization": "Bearer wrong-token"})
    assert response.status_code == 401


def test_unknown_mode_cannot_make_engine_ready(monkeypatch):
    class UnknownModeAdapter:
        async def status(self):
            return AdapterStatus(
                loaded=True,
                qualified_modes=("not-a-product-mode",),
                model_name="unapproved",
                model_version="test",
                reason="Invalid test mode.",
            )

        async def infer(self, *, mode, source, identity):
            raise AssertionError("Inference must not run for an unqualified mode.")

    monkeypatch.setattr(main, "adapter", UnknownModeAdapter())
    response = client(monkeypatch).get("/ready", headers={"Authorization": "Bearer " + "t" * 48})
    assert response.status_code == 200
    assert response.json()["ready"] is False
    assert response.json()["qualified_modes"] == []
