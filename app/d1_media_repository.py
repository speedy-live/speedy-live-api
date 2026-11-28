"""D1 media metadata repository with ownership-scoped queries.

Storage bytes live in private KV staging storage; this repository only stores opaque object keys
and metadata. Each method is async and receives a request-scoped D1 binding.
"""
import uuid
from datetime import datetime, timezone

from .cloudflare_d1 import D1Store


def _now():
    return datetime.now(timezone.utc).isoformat()


class D1MediaRepository:
    def __init__(self, binding):
        self.db = D1Store(binding)

    async def create_asset(self, account_id: str, storage_key: str,
                           filename: str, mime_type: str, byte_size: int,
                           sha256: str, consent_version: str, purpose: str) -> dict:
        media_id = str(uuid.uuid4())
        created = _now()
        consent_id = str(uuid.uuid4())
        await self.db.batch([
            ("""INSERT INTO media_assets
                (id,account_id,storage_key,original_filename,mime_type,byte_size,sha256,created_at)
                VALUES(?,?,?,?,?,?,?,?)""",
             (media_id, account_id, storage_key, filename[:180], mime_type,
              byte_size, sha256, created)),
            ("""INSERT INTO media_consent_events
                (id,account_id,media_id,consent_version,purpose,accepted_at)
                VALUES(?,?,?,?,?,?)""",
             (consent_id, account_id, media_id, consent_version, purpose, created)),
        ])
        # Return the values committed by the atomic batch. Avoid a follow-up
        # SELECT that could fail after commit and make the caller delete the
        # KV value while leaving its D1 metadata behind.
        return {
            "id": media_id,
            "account_id": account_id,
            "storage_key": storage_key,
            "original_filename": filename[:180],
            "mime_type": mime_type,
            "byte_size": byte_size,
            "sha256": sha256,
            "created_at": created,
            "deleted_at": None,
            "consent_active": True,
        }

    async def get_asset(self, account_id: str, media_id: str):
        return await self.db.first(
            """SELECT m.id,m.account_id,m.storage_key,m.original_filename,m.mime_type,
                      m.byte_size,m.sha256,m.created_at,m.deleted_at,
                      EXISTS(SELECT 1 FROM media_consent_events c
                        WHERE c.media_id=m.id AND c.account_id=m.account_id
                          AND c.revoked_at IS NULL) AS consent_active
               FROM media_assets m WHERE m.id=? AND m.account_id=?""",
            (media_id, account_id),
        )

    async def list_assets(self, account_id: str) -> list[dict]:
        return await self.db.all(
            """SELECT m.id,m.original_filename,m.mime_type,m.byte_size,m.sha256,
                      m.created_at,m.deleted_at,
                      EXISTS(SELECT 1 FROM media_consent_events c
                        WHERE c.media_id=m.id AND c.account_id=m.account_id
                          AND c.revoked_at IS NULL) AS consent_active
               FROM media_assets m
               WHERE m.account_id=? AND m.deleted_at IS NULL
               ORDER BY m.created_at DESC LIMIT 100""",
            (account_id,),
        )

    async def request_delete(self, account_id: str, media_id: str) -> bool:
        asset = await self.get_asset(account_id, media_id)
        if not asset or asset["deleted_at"]:
            return False
        deleted = _now()
        # Conditional update ensures only a still-live, owned asset is tombstoned.
        await self.db.batch([
            ("""UPDATE media_assets SET deleted_at=?
                WHERE id=? AND account_id=? AND deleted_at IS NULL""",
             (deleted, media_id, account_id)),
            ("""UPDATE media_consent_events SET revoked_at=?
                WHERE media_id=? AND account_id=? AND revoked_at IS NULL""",
             (deleted, media_id, account_id)),
            ("""INSERT OR IGNORE INTO media_deletion_queue
                (media_id,storage_key,requested_at,attempts,completed_at,last_error)
                VALUES(?,?,?,0,NULL,NULL)""",
             (media_id, asset["storage_key"], deleted)),
        ])
        return True

    async def get_pending_deletion(self, media_id: str):
        return await self.db.first(
            """SELECT media_id,storage_key,attempts FROM media_deletion_queue
               WHERE media_id=? AND completed_at IS NULL""",
            (media_id,),
        )

    async def pending_deletions(self, limit: int = 50) -> list[dict]:
        return await self.db.all(
            """SELECT media_id,storage_key,attempts FROM media_deletion_queue
               WHERE completed_at IS NULL AND attempts < 5 ORDER BY requested_at LIMIT ?""",
            (max(1, min(limit, 500)),),
        )

    async def mark_deletion_success(self, media_id: str) -> None:
        await self.db.run(
            """UPDATE media_deletion_queue
               SET completed_at=?,attempts=attempts+1,last_error=NULL
               WHERE media_id=? AND completed_at IS NULL""",
            (_now(), media_id),
        )

    async def mark_deletion_failure(self, media_id: str, error: str) -> None:
        await self.db.run(
            """UPDATE media_deletion_queue
               SET attempts=attempts+1,last_error=?
               WHERE media_id=? AND completed_at IS NULL""",
            (error[:500], media_id),
        )
