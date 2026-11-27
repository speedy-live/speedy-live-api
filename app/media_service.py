"""Ownership-aware media metadata and consent records."""
import hashlib
import uuid
from datetime import datetime, timezone

from . import account_store
from . import media_storage

CONSENT_VERSION = "photo-processing-v1"
CONSENT_PURPOSE = "Store this photo privately so you can request photo-animation processing. The photo is not used to train models."


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def create_asset(account_id: str, filename: str, mime_type: str, data: bytes) -> dict:
    media_id = str(uuid.uuid4())
    key = media_storage.save_private(data)
    created = now_iso()
    try:
        with account_store.connect() as db:
            db.execute(
                """INSERT INTO media_assets
                (id,account_id,storage_key,original_filename,mime_type,byte_size,sha256,created_at)
                VALUES(?,?,?,?,?,?,?,?)""",
                (media_id, account_id, key, filename[:180], mime_type, len(data),
                 hashlib.sha256(data).hexdigest(), created),
            )
            db.execute(
                """INSERT INTO media_consent_events
                (id,account_id,media_id,consent_version,purpose,accepted_at)
                VALUES(?,?,?,?,?,?)""",
                (str(uuid.uuid4()), account_id, media_id, CONSENT_VERSION, CONSENT_PURPOSE, created),
            )
    except Exception:
        media_storage.delete_private(key)
        raise
    return get_asset(account_id, media_id)


def get_asset(account_id: str, media_id: str):
    with account_store.connect() as db:
        row = db.execute(
            """SELECT m.id,m.original_filename,m.mime_type,m.byte_size,m.sha256,m.created_at,
                      m.storage_key,m.deleted_at,
                      EXISTS(SELECT 1 FROM media_consent_events c
                        WHERE c.media_id=m.id AND c.account_id=m.account_id
                          AND c.revoked_at IS NULL) AS consent_active
               FROM media_assets m WHERE m.id=? AND m.account_id=?""",
            (media_id, account_id),
        ).fetchone()
    return dict(row) if row else None


def list_assets(account_id: str) -> list[dict]:
    with account_store.connect() as db:
        rows = db.execute(
            """SELECT m.id,m.original_filename,m.mime_type,m.byte_size,m.sha256,m.created_at,
                      m.deleted_at,
                      EXISTS(SELECT 1 FROM media_consent_events c
                        WHERE c.media_id=m.id AND c.account_id=m.account_id
                          AND c.revoked_at IS NULL) AS consent_active
               FROM media_assets m WHERE m.account_id=? AND m.deleted_at IS NULL
               ORDER BY m.created_at DESC LIMIT 100""",
            (account_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def delete_asset(account_id: str, media_id: str) -> bool:
    asset = get_asset(account_id, media_id)
    if not asset or asset["deleted_at"]:
        return False
    deleted = now_iso()
    # Hide the asset and revoke consent immediately; physical deletion is queued
    # so a transient storage failure cannot lose the deletion request.
    with account_store.connect() as db:
        db.execute(
            "UPDATE media_assets SET deleted_at=? WHERE id=? AND account_id=? AND deleted_at IS NULL",
            (deleted, media_id, account_id),
        )
        db.execute(
            "UPDATE media_consent_events SET revoked_at=? WHERE media_id=? AND account_id=? AND revoked_at IS NULL",
            (deleted, media_id, account_id),
        )
        db.execute(
            """INSERT OR IGNORE INTO media_deletion_queue
            (media_id,storage_key,requested_at,attempts,completed_at,last_error)
            VALUES(?,?,?,0,NULL,NULL)""",
            (media_id, asset["storage_key"], deleted),
        )
    process_deletion_queue(limit=1)
    return True


def process_deletion_queue(limit: int = 50) -> dict:
    processed = 0
    failed = 0
    with account_store.connect() as db:
        rows = db.execute(
            """SELECT media_id,storage_key FROM media_deletion_queue
               WHERE completed_at IS NULL ORDER BY requested_at LIMIT ?""",
            (max(1, min(limit, 500)),),
        ).fetchall()
    for row in rows:
        try:
            media_storage.delete_private(row["storage_key"])
            with account_store.connect() as db:
                db.execute(
                    """UPDATE media_deletion_queue SET completed_at=?,attempts=attempts+1,last_error=NULL
                       WHERE media_id=? AND completed_at IS NULL""",
                    (now_iso(), row["media_id"]),
                )
            processed += 1
        except Exception as exc:
            with account_store.connect() as db:
                db.execute(
                    """UPDATE media_deletion_queue SET attempts=attempts+1,last_error=?
                       WHERE media_id=? AND completed_at IS NULL""",
                    (str(exc)[:500], row["media_id"]),
                )
            failed += 1
    return {"processed": processed, "failed": failed}
