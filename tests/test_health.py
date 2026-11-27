from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_reports_process_liveness():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "speedy-live-api"}


def test_readiness_does_not_claim_unbuilt_capabilities():
    response = client.get("/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "not_ready_for_customer_workloads"
    assert body["animation_engine"]["available"] is False
    assert body["animation_engine"]["qualified"] is False
    assert body["customer_authentication"] == "not_implemented"
