"""Durable processing-job records with strict account scoping."""
from __future__ import annotations
import uuid
from datetime import datetime, timezone

from .cloudflare_d1 import D1Store

VALID_MODES = {"photo", "face", "body", "movement", "full"}
TERMINAL = {"completed", "failed", "cancelled"}


def _now():
    return datetime.now(timezone.utc).isoformat()


class D1ProcessingJobRepository:
    def __init__(self, binding):
        self.db = D1Store(binding)

    async def create(self, account_id: str, source_media_id: str,
                     identity_id: str, mode: str) -> dict:
        if mode not in VALID_MODES:
            raise ValueError("Unsupported processing mode")
        now = _now()
        job_id = str(uuid.uuid4())
        await self.db.run(
            """INSERT INTO processing_jobs
               (id,account_id,source_media_id,identity_id,mode,status,progress,stage,created_at,updated_at)
               VALUES(?,?,?,?,?,'queued',0,'queued',?,?)""",
            (job_id, account_id, source_media_id, identity_id, mode, now, now),
        )
        return {
            "id": job_id, "account_id": account_id, "source_media_id": source_media_id,
            "identity_id": identity_id, "mode": mode, "status": "queued",
            "progress": 0, "stage": "queued", "created_at": now, "updated_at": now,
            "result_storage_key": None, "result_mime_type": None, "result_byte_size": None,
        }

    async def get(self, account_id: str, job_id: str):
        return await self.db.first(
            """SELECT id,source_media_id,identity_id,mode,status,progress,stage,
                      result_mime_type,result_byte_size,error_code,created_at,updated_at,
                      started_at,completed_at,cancelled_at
               FROM processing_jobs WHERE id=? AND account_id=?""",
            (job_id, account_id),
        )

    async def list(self, account_id: str, limit: int = 50) -> list[dict]:
        return await self.db.all(
            """SELECT id,source_media_id,identity_id,mode,status,progress,stage,
                      result_mime_type,result_byte_size,error_code,created_at,updated_at,
                      started_at,completed_at,cancelled_at
               FROM processing_jobs WHERE account_id=?
               ORDER BY created_at DESC LIMIT ?""",
            (account_id, max(1, min(limit, 100))),
        )

    async def get_for_worker(self, job_id: str):
        """Internal queue lookup; never expose this unscoped method through customer routes."""
        return await self.db.first(
            """SELECT id,account_id,source_media_id,identity_id,mode,status
               FROM processing_jobs WHERE id=?""",
            (job_id,),
        )

    async def recover_stale_processing(self, stale_before: str) -> int:
        """Reset abandoned worker claims after the maximum inference request window."""
        result = await self.db.run(
            """UPDATE processing_jobs SET status='queued',stage='recovered',
                      updated_at=?
               WHERE status='processing' AND updated_at<?""",
            (_now(), stale_before),
        )
        return int(result["changes"])

    async def list_queued_for_dispatch(self, limit: int = 100) -> list[dict]:
        return await self.db.all(
            """SELECT id FROM processing_jobs WHERE status='queued'
               ORDER BY created_at ASC LIMIT ?""",
            (max(1, min(limit, 100)),),
        )

    async def get_result(self, account_id: str, job_id: str):
        return await self.db.first(
            """SELECT result_storage_key,result_mime_type,result_byte_size
               FROM processing_jobs
               WHERE id=? AND account_id=? AND status='completed'
                 AND result_storage_key IS NOT NULL""",
            (job_id, account_id),
        )

    async def cancel(self, account_id: str, job_id: str) -> bool:
        now = _now()
        result = await self.db.run(
            """UPDATE processing_jobs SET status='cancelled',stage='cancelled',
                      cancelled_at=?,updated_at=?
               WHERE id=? AND account_id=? AND status IN ('queued','processing')""",
            (now, now, job_id, account_id),
        )
        return result["changes"] == 1

    async def mark_processing(self, job_id: str) -> bool:
        """Atomically claim a queued job; cancelled or already claimed jobs cannot restart."""
        now = _now()
        result = await self.db.run(
            """UPDATE processing_jobs SET status='processing',stage='starting',
                      started_at=COALESCE(started_at,?),updated_at=?
               WHERE id=? AND status='queued'""",
            (now, now, job_id),
        )
        return result["changes"] == 1

    async def requeue_for_retry(self, job_id: str) -> bool:
        """Return a transiently failed attempt to queued so a queue retry can claim it."""
        now = _now()
        result = await self.db.run(
            """UPDATE processing_jobs SET status='queued',stage='retry_wait',
                      updated_at=?
               WHERE id=? AND status='processing'""",
            (now, job_id),
        )
        return result["changes"] == 1

    async def update_progress(self, job_id: str, progress: int, stage: str) -> bool:
        if not 0 <= progress < 100:
            raise ValueError("Non-terminal progress must be between 0 and 99")
        now = _now()
        result = await self.db.run(
            """UPDATE processing_jobs SET status='processing',progress=?,stage=?,updated_at=?,
                      started_at=COALESCE(started_at,?)
               WHERE id=? AND status IN ('queued','processing') AND progress<=?""",
            (progress, stage[:80], now, now, job_id, progress),
        )
        return result["changes"] == 1

    async def mark_failed(self, job_id: str, error_code: str) -> bool:
        now = _now()
        result = await self.db.run(
            """UPDATE processing_jobs SET status='failed',stage='failed',
                      error_code=?,updated_at=?,completed_at=?
               WHERE id=? AND status IN ('queued','processing')""",
            (error_code[:80], now, now, job_id),
        )
        return result["changes"] == 1

    async def mark_completed(self, job_id: str, storage_key: str,
                             mime_type: str, byte_size: int) -> bool:
        if not storage_key or mime_type not in {"image/png", "image/jpeg", "image/webp"} or byte_size <= 0:
            raise ValueError("A valid private result object is required")
        now = _now()
        result = await self.db.run(
            """UPDATE processing_jobs SET status='completed',progress=100,stage='completed',
                      result_storage_key=?,result_mime_type=?,result_byte_size=?,
                      updated_at=?,completed_at=?
               WHERE id=? AND status IN ('queued','processing')""",
            (storage_key, mime_type, byte_size, now, now, job_id),
        )
        return result["changes"] == 1
