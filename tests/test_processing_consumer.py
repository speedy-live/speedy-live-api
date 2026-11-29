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


@pytest.mark.asyncio
async def test_processing_consumer_acknowledges_invalid_payload_without_database_access():
    message = Message({"unexpected": "data"})
    result = await processing_consumer.process_processing_message(message, object())
    assert result is False
    assert message.acked is True
    assert message.retry_delay is None


@pytest.mark.asyncio
async def test_processing_consumer_acknowledges_missing_job_id_without_inference(monkeypatch):
    class Jobs:
        def __init__(self, binding):
            pass

        async def get_for_worker(self, job_id):
            return None

    monkeypatch.setattr(processing_consumer, "D1ProcessingJobRepository", Jobs)
    message = Message({"type": "processing_job", "schema_version": 1, "job_id": "missing"})
    result = await processing_consumer.process_processing_message(message, type("Env", (), {"DB": object()})())
    assert result is True
    assert message.acked is True
    assert message.retry_delay is None
