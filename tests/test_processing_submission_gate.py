from fastapi import Depends, Request

from app import cloudflare_app


def test_processing_submission_fails_closed_until_engine_is_qualified(monkeypatch):
    created = []

    class Jobs:
        def __init__(self, binding):
            pass

        async def create(self, *args):
            created.append(args)
            return {"id": "should-not-exist"}

    async def auth(request: Request, credentials=Depends(cloudflare_app.bearer)):
        return (
            {"id": "customer-1", "role": "customer", "is_verified": 1, "is_active": 1},
            {"jti": "test-token"},
        )

    monkeypatch.setattr(cloudflare_app, "D1ProcessingJobRepository", Jobs)
    cloudflare_app.app.dependency_overrides[cloudflare_app._account_from_token] = auth
    try:
        from fastapi.testclient import TestClient
        response = TestClient(cloudflare_app.app).post(
            "/processing/jobs",
            json={"media_id": "photo-1", "identity_id": "identity-1", "mode": "photo"},
            headers={"Authorization": "Bearer test"},
        )
        assert response.status_code == 503
        assert "not available yet" in response.json()["detail"]
        assert created == []
    finally:
        cloudflare_app.app.dependency_overrides.pop(cloudflare_app._account_from_token, None)
