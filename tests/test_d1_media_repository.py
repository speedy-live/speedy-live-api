import pytest

from app.d1_media_repository import D1MediaRepository


class Statement:
    def __init__(self, sql, calls):
        self.sql, self.calls, self.params = sql, calls, ()

    def bind(self, *params):
        self.params = params
        return self

    async def first(self):
        self.calls.append(("first", self.sql, self.params))
        if "FROM media_assets" in self.sql:
            return {
                "id": "media-1", "account_id": self.params[1],
                "storage_key": "ab/photo.bin", "deleted_at": None,
                "consent_active": 1,
            }
        return None

    async def all(self):
        self.calls.append(("all", self.sql, self.params))
        return {"results": [{"id": "media-1"}]}

    async def run(self):
        self.calls.append(("run", self.sql, self.params))
        return {"success": True, "meta": {"changes": 1}}


class FakeD1:
    def __init__(self):
        self.calls = []

    def prepare(self, sql):
        return Statement(sql, self.calls)

    async def batch(self, statements):
        self.calls.append(("batch", [s.sql for s in statements]))
        return [{"success": True, "meta": {"changes": 1}} for _ in statements]


@pytest.mark.asyncio
async def test_media_repository_creates_asset_and_consent_together():
    binding = FakeD1()
    repo = D1MediaRepository(binding)
    asset = await repo.create_asset(
        "customer-1", "ab/photo.bin", "portrait.png", "image/png",
        128, "a" * 64, "photo-processing-v1", "customer-requested animation",
    )
    import uuid
    uuid.UUID(asset["id"])
    assert asset["account_id"] == "customer-1"
    assert asset["storage_key"] == "ab/photo.bin"
    assert asset["consent_active"] is True
    batch = next(call for call in binding.calls if call[0] == "batch")
    assert len(batch[1]) == 2
    assert "INSERT INTO media_assets" in batch[1][0]
    assert "INSERT INTO media_consent_events" in batch[1][1]


@pytest.mark.asyncio
async def test_media_repository_scopes_reads_and_lists_to_owner():
    binding = FakeD1()
    repo = D1MediaRepository(binding)
    asset = await repo.get_asset("customer-1", "media-1")
    assert asset["account_id"] == "customer-1"
    assert binding.calls[-1][2] == ("media-1", "customer-1")
    items = await repo.list_assets("customer-1")
    assert items == [{"id": "media-1"}]
    assert binding.calls[-1][2] == ("customer-1",)


@pytest.mark.asyncio
async def test_media_repository_tombstones_and_queues_only_owned_asset():
    binding = FakeD1()
    repo = D1MediaRepository(binding)
    assert await repo.request_delete("customer-1", "media-1") is True
    batch = [call for call in binding.calls if call[0] == "batch"][-1]
    assert len(batch[1]) == 3
    assert "UPDATE media_assets" in batch[1][0]
    assert "UPDATE media_consent_events" in batch[1][1]
    assert "INSERT OR IGNORE INTO media_deletion_queue" in batch[1][2]


@pytest.mark.asyncio
async def test_media_repository_rejects_unknown_asset_delete():
    class MissingD1(FakeD1):
        def prepare(self, sql):
            statement = Statement(sql, self.calls)
            async def no_row():
                self.calls.append(("first", sql, ()))
                return None
            statement.first = no_row
            return statement
    binding = MissingD1()
    repo = D1MediaRepository(binding)
    assert await repo.request_delete("customer-1", "missing") is False
    assert not any(call[0] == "batch" for call in binding.calls)


@pytest.mark.asyncio
async def test_pending_deletion_query_excludes_exhausted_retry_records():
    binding = FakeD1()
    repo = D1MediaRepository(binding)
    await repo.pending_deletions(limit=100)
    sql = binding.calls[-1][1]
    assert "attempts < 5" in sql


class FakeMessage:
    def __init__(self, body):
        self.body = body
        self.acked = False
        self.retry_delay = None

    def ack(self):
        self.acked = True

    def retry(self, delaySeconds=None):
        self.retry_delay = delaySeconds


class FakeDeletionRepository:
    def __init__(self, binding):
        self.binding = binding
        self.deleted = False
        self.failed = None

    async def get_pending_deletion(self, media_id):
        if self.binding.get("missing"):
            return None
        return {"storage_key": "ab/private-photo.bin"}

    async def mark_deletion_success(self, media_id):
        self.deleted = True

    async def mark_deletion_failure(self, media_id, error):
        self.failed = error


class FakeDeletionStorage:
    def __init__(self, bucket):
        self.bucket = bucket

    async def delete(self, key):
        if self.bucket.get("fail"):
            raise RuntimeError("temporary R2 failure")
        self.bucket["deleted_key"] = key


@pytest.mark.asyncio
async def test_deletion_consumer_deletes_object_then_acknowledges(monkeypatch):
    from app import media_deletion_consumer

    repository = FakeDeletionRepository({})
    monkeypatch.setattr(
        media_deletion_consumer, "D1MediaRepository", lambda binding: repository
    )
    monkeypatch.setattr(
        media_deletion_consumer, "R2PrivateStorage", FakeDeletionStorage
    )
    bucket = {}
    message = FakeMessage({"media_id": "media-1"})

    result = await media_deletion_consumer.process_deletion_message(
        message, {}, bucket
    )

    assert result is True
    assert bucket["deleted_key"] == "ab/private-photo.bin"
    assert repository.deleted is True
    assert message.acked is True
    assert message.retry_delay is None


@pytest.mark.asyncio
async def test_deletion_consumer_retries_when_r2_delete_fails(monkeypatch):
    from app import media_deletion_consumer

    repository = FakeDeletionRepository({})
    monkeypatch.setattr(
        media_deletion_consumer, "D1MediaRepository", lambda binding: repository
    )
    monkeypatch.setattr(
        media_deletion_consumer, "R2PrivateStorage", FakeDeletionStorage
    )
    message = FakeMessage({"media_id": "media-1"})

    result = await media_deletion_consumer.process_deletion_message(
        message, {}, {"fail": True}
    )

    assert result is False
    assert repository.deleted is False
    assert repository.failed == "temporary R2 failure"
    assert message.acked is False
    assert message.retry_delay == 60


@pytest.mark.asyncio
async def test_deletion_consumer_acknowledges_missing_or_completed_job(monkeypatch):
    from app import media_deletion_consumer

    repository = FakeDeletionRepository({"missing": True})
    monkeypatch.setattr(
        media_deletion_consumer, "D1MediaRepository", lambda binding: repository
    )
    monkeypatch.setattr(
        media_deletion_consumer, "R2PrivateStorage", FakeDeletionStorage
    )
    message = FakeMessage({"media_id": "already-finished"})

    result = await media_deletion_consumer.process_deletion_message(
        message, {}, {}
    )

    assert result is True
    assert message.acked is True


@pytest.mark.asyncio
async def test_deletion_consumer_acknowledges_invalid_message():
    from app.media_deletion_consumer import process_deletion_message

    message = FakeMessage({"unexpected": "payload"})
    result = await process_deletion_message(message, None, None)

    assert result is False
    assert message.acked is True
    assert message.retry_delay is None
