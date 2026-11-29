import pytest

from app.d1_processing_job_repository import D1ProcessingJobRepository


class Statement:
    def __init__(self, sql, calls):
        self.sql = sql
        self.calls = calls
        self.params = ()

    def bind(self, *params):
        self.params = params
        return self

    async def run(self):
        self.calls.append(("run", self.sql, self.params))
        return {"success": True, "meta": {"changes": 1}}

    async def first(self):
        self.calls.append(("first", self.sql, self.params))
        return {"id": "job-1", "status": "queued"} if "SELECT" in self.sql else None

    async def all(self):
        self.calls.append(("all", self.sql, self.params))
        return {"results": [{"id": "job-1"}]}


class FakeD1:
    def __init__(self):
        self.calls = []

    def prepare(self, sql):
        return Statement(sql, self.calls)


@pytest.mark.asyncio
async def test_create_processing_job_is_queued_and_customer_scoped():
    binding = FakeD1()
    repo = D1ProcessingJobRepository(binding)
    job = await repo.create("customer-1", "media-1", "identity-1", "photo")
    assert job["status"] == "queued"
    assert job["progress"] == 0
    assert job["account_id"] == "customer-1"
    call = binding.calls[-1]
    assert call[0] == "run"
    assert call[2][1:5] == ("customer-1", "media-1", "identity-1", "photo")


@pytest.mark.asyncio
async def test_create_rejects_unknown_mode_before_database_write():
    binding = FakeD1()
    with pytest.raises(ValueError, match="Unsupported"):
        await D1ProcessingJobRepository(binding).create(
            "customer-1", "media-1", "identity-1", "invented"
        )
    assert binding.calls == []


@pytest.mark.asyncio
async def test_get_and_list_always_filter_by_customer():
    binding = FakeD1()
    repo = D1ProcessingJobRepository(binding)
    assert await repo.get("customer-1", "job-1")
    assert binding.calls[-1][2] == ("job-1", "customer-1")
    assert await repo.list("customer-2") == [{"id": "job-1"}]
    assert binding.calls[-1][2] == ("customer-2", 50)


@pytest.mark.asyncio
async def test_cancel_only_updates_jobs_owned_by_customer_and_not_terminal():
    binding = FakeD1()
    assert await D1ProcessingJobRepository(binding).cancel("customer-1", "job-1")
    call = binding.calls[-1]
    assert call[2][2:] == ("job-1", "customer-1")
    assert "status IN ('queued','processing')" in call[1]


@pytest.mark.asyncio
async def test_progress_must_be_monotonic_range_below_completion():
    binding = FakeD1()
    repo = D1ProcessingJobRepository(binding)
    with pytest.raises(ValueError):
        await repo.update_progress("job-1", 100, "complete")
    assert await repo.update_progress("job-1", 35, "rendering")
    assert binding.calls[-1][2][-2:] == ("job-1", 35)
    assert "progress<=?" in binding.calls[-1][1]


@pytest.mark.asyncio
async def test_completion_requires_private_result_metadata():
    binding = FakeD1()
    repo = D1ProcessingJobRepository(binding)
    with pytest.raises(ValueError):
        await repo.mark_completed("job-1", "", "image/png", 12)
    with pytest.raises(ValueError):
        await repo.mark_completed("job-1", "private/result", "text/html", 12)
    assert await repo.mark_completed("job-1", "private/result", "image/png", 1234)
    call = binding.calls[-1]
    assert call[2][:3] == ("private/result", "image/png", 1234)
    assert "status IN ('queued','processing')" in call[1]


@pytest.mark.asyncio
async def test_failure_transition_does_not_overwrite_terminal_job():
    binding = FakeD1()
    assert await D1ProcessingJobRepository(binding).mark_failed("job-1", "engine_unavailable")
    assert "status IN ('queued','processing')" in binding.calls[-1][1]


@pytest.mark.asyncio
async def test_job_claim_is_atomic_and_only_claims_queued_jobs():
    binding = FakeD1()
    assert await D1ProcessingJobRepository(binding).mark_processing("job-1")
    call = binding.calls[-1]
    assert "status='processing'" in call[1]
    assert "WHERE id=? AND status='queued'" in call[1]
    assert call[2][-1] == "job-1"


@pytest.mark.asyncio
async def test_progress_update_moves_job_to_processing():
    binding = FakeD1()
    assert await D1ProcessingJobRepository(binding).update_progress("job-1", 20, "preparing")
    assert "status='processing'" in binding.calls[-1][1]


@pytest.mark.asyncio
async def test_transient_retry_requeues_only_processing_jobs():
    binding = FakeD1()
    repo = D1ProcessingJobRepository(binding)
    assert await repo.requeue_for_retry("job-1")
    sql = binding.calls[-1][1]
    assert "status='queued'" in sql
    assert "WHERE id=? AND status='processing'" in sql


@pytest.mark.asyncio
async def test_scheduled_recovery_queries_only_queued_jobs_and_caps_batch():
    binding = FakeD1()
    repo = D1ProcessingJobRepository(binding)
    assert await repo.recover_stale_processing("2026-11-29T00:00:00+00:00") == 1
    assert "status='processing'" in binding.calls[-1][1]
    rows = await repo.list_queued_for_dispatch(limit=500)
    assert rows == [{"id": "job-1"}]
    assert binding.calls[-1][2] == (100,)
