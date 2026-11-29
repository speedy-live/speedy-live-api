import httpx
import pytest

from app import processing_consumer


class Message:
    def __init__(self, body, attempts=1):
        self.body = body
        self.attempts = attempts
        self.acked = False
        self.retry_delay = None

    def ack(self):
        self.acked = True

    def retry(self, delaySeconds=None):
        self.retry_delay = delaySeconds


class FakeJobs:
    def __init__(self, binding):
        pass

    async def get_for_worker(self, job_id):
        return {
            "id": job_id, "account_id": "customer-1", "source_media_id": "source",
            "identity_id": "identity", "mode": "photo", "status": "queued",
        }

    async def mark_processing(self, job_id):
        return True

    async def update_progress(self, job_id, progress, stage):
        return True

    async def requeue_for_retry(self, job_id):
        self.requeued = True
        return True

    async def mark_failed(self, job_id, code):
        raise AssertionError("Transient network failure must not immediately fail the job")


class FakeD1:
    async def first(self, sql, params):
        return {
            "manifest_json": (
                '{"owner_account_id":"customer-1",'
                '"consent":{"granted":true,"purpose":"photorealistic-live-swap"},'
                '"requested_modes":["photo"],'
                '"photos":[{"media_id":"identity-photo"}]}'
            )
        }


class FakeMedia:
    def __init__(self, binding):
        pass

    async def get_asset(self, owner, media_id):
        return {
            "deleted_at": None, "consent_active": True, "storage_key": media_id,
            "mime_type": "image/png", "original_filename": media_id + ".png",
        }


class FakeStorage:
    def __init__(self, binding):
        pass

    async def get(self, key):
        return b"valid-image-placeholder"


class FakeClient:
    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def get(self, *args, **kwargs):
        class Response:
            def raise_for_status(self):
                return None
            def json(self):
                return {"available": True, "qualified_modes": ["photo"]}
        return Response()

    async def post(self, *args, **kwargs):
        raise httpx.ConnectError("temporary GPU outage")


@pytest.mark.asyncio
async def test_transient_gpu_connection_failure_requeues_processing_job(monkeypatch):
    monkeypatch.setattr(processing_consumer, "D1Store", lambda binding: FakeD1())
    monkeypatch.setattr(processing_consumer, "D1ProcessingJobRepository", FakeJobs)
    monkeypatch.setattr(processing_consumer, "D1MediaRepository", FakeMedia)
    monkeypatch.setattr(processing_consumer, "KVPrivateStorage", FakeStorage)
    monkeypatch.setattr(processing_consumer, "validate_image", lambda data, mime: ("image/png", 2, 2))
    monkeypatch.setattr(processing_consumer.httpx, "AsyncClient", FakeClient)

    message = Message(
        {"type": "processing_job", "schema_version": 1, "job_id": "job-1"},
        attempts=2,
    )
    env = type("Env", (), {
        "DB": object(), "MEDIA_KV": object(),
        "ENGINE_BASE_URL": "https://gpu.internal.example",
        "ENGINE_SERVICE_TOKEN": "s" * 40,
    })()
    result = await processing_consumer.process_processing_message(message, env)
    assert result is False
    assert message.retry_delay == 60
    assert message.acked is False
