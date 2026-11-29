from fastapi import Depends, Request

from app import cloudflare_app


def test_processing_job_routes_filter_by_customer(monkeypatch):
    seen = []

    class Jobs:
        def __init__(self, binding):
            pass

        async def list(self, owner, limit):
            seen.append(("list", owner, limit))
            return [{"id": "job-1"}]

        async def get(self, owner, job_id):
            seen.append(("get", owner, job_id))
            return {"id": job_id}

        async def cancel(self, owner, job_id):
            seen.append(("cancel", owner, job_id))
            return True

    async def auth(request: Request, credentials=Depends(cloudflare_app.bearer)):
        return ({"id": "customer-1", "role": "customer"}, {"jti": "test"})

    monkeypatch.setattr(cloudflare_app, "D1ProcessingJobRepository", Jobs)
    cloudflare_app.app.dependency_overrides[cloudflare_app._account_from_token] = auth
    try:
        from fastapi.testclient import TestClient
        response = TestClient(cloudflare_app.app).get(
            "/processing/jobs", headers={"Authorization": "Bearer test"}
        )
        assert response.status_code == 200
        assert seen == [("list", "customer-1", 100)]
    finally:
        cloudflare_app.app.dependency_overrides.pop(cloudflare_app._account_from_token, None)
