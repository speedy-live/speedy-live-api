import pytest

from app.media_deletion_consumer import process_deletion_message


class Statement:
    def __init__(self, sql, calls):
        self.sql, self.calls, self.params = sql, calls, ()

    def bind(self, *params):
        self.params = params
        return self

    async def first(self):
        self.calls.append(("first", self.sql, self.params))
        if "FROM media_deletion_queue" in self.sql:
            return {"media_id": "media-1", "storage_key": "aa/photo.bin", "attempts": 0}
        return None

    async def all(self):
        return {"results": []}

    async def run(self):
        self.calls.append(("run", self.sql, self.params))
        return {"success": True, "meta": {"changes": 1}}


class FakeD1:
    def __init__(self):
        self.calls = []

    def prepare(self, sql):
        return Statement(sql, self.calls)


class FakeR2:
    def __init__(self, fail=False):
        self.fail = fail
        self.deleted = []

    async def delete(self, key):
        if self.fail:
            raise RuntimeError("temporary R2 failure")
        self.deleted.append(key)


class Message:
    def __init__(self, body):
        self.body = body
        self.acked = False
        self.retry_delay = None

    def ack(self):
        self.acked = True

    def retry(self, delaySeconds=None):
        self.retry_delay = delaySeconds


@pytest.mark.asyncio
async def test_queue_deletion_consumer_deletes_private_object_and_acks():
    d1, r2, message = FakeD1(), FakeR2(), Message({"media_id": "media-1"})
    assert await process_deletion_message(message, d1, r2) is True
    assert r2.deleted == ["aa/photo.bin"]
    assert message.acked is True
    assert message.retry_delay is None
    assert any("completed_at=?" in call[1] for call in d1.calls if call[0] == "run")


@pytest.mark.asyncio
async def test_queue_deletion_consumer_retries_transient_r2_failure():
    d1, r2, message = FakeD1(), FakeR2(fail=True), Message({"media_id": "media-1"})
    assert await process_deletion_message(message, d1, r2) is False
    assert message.acked is False
    assert message.retry_delay == 60
    assert any("last_error=?" in call[1] for call in d1.calls if call[0] == "run")


@pytest.mark.asyncio
async def test_queue_deletion_consumer_acks_invalid_message_without_storage_access():
    message = Message({"unexpected": "payload"})
    assert await process_deletion_message(message, FakeD1(), FakeR2()) is False
    assert message.acked is True
    assert message.retry_delay is None


@pytest.mark.asyncio
async def test_deletion_consumer_converts_workers_javascript_message_body():
    class JavaScriptMessageBody:
        def to_py(self):
            return {"media_id": "media-1"}

    d1, r2 = FakeD1(), FakeR2()
    message = Message(JavaScriptMessageBody())

    assert await process_deletion_message(message, d1, r2) is True
    assert r2.deleted == ["aa/photo.bin"]
    assert message.acked is True
    assert message.retry_delay is None


@pytest.mark.asyncio
async def test_queue_deletion_consumer_parses_json_text_message():
    d1, r2 = FakeD1(), FakeR2()
    message = Message('{"media_id":"media-1"}')

    assert await process_deletion_message(message, d1, r2) is True
    assert r2.deleted == ["aa/photo.bin"]
    assert message.acked is True


@pytest.mark.asyncio
async def test_queue_deletion_consumer_decodes_javascript_string_proxy():
    class JavaScriptStringProxy:
        def to_py(self):
            return '{"media_id":"media-1"}'

    d1, r2 = FakeD1(), FakeR2()
    message = Message(JavaScriptStringProxy())

    assert await process_deletion_message(message, d1, r2) is True
    assert r2.deleted == ["aa/photo.bin"]
    assert message.acked is True
