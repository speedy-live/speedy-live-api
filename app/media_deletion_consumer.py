"""Cloudflare Queue consumer logic for durable private-media deletion."""
from .d1_media_repository import D1MediaRepository
from .cloudflare_media_storage import R2PrivateStorage


async def process_deletion_message(message, d1_binding, r2_binding) -> bool:
    """Return True only after deletion is confirmed or already completed."""
    body = message.body
    media_id = body.get("media_id") if isinstance(body, dict) else None
    if not isinstance(media_id, str) or not media_id:
        # Invalid queue payloads must not be retried forever.
        message.ack()
        return False

    repository = D1MediaRepository(d1_binding)
    storage = R2PrivateStorage(r2_binding)
    row = await repository.get_pending_deletion(media_id)
    if row is None:
        # Missing/completed jobs are idempotently acknowledged.
        message.ack()
        return True

    try:
        await storage.delete(row["storage_key"])
        await repository.mark_deletion_success(media_id)
        message.ack()
        return True
    except Exception as exc:
        await repository.mark_deletion_failure(media_id, str(exc))
        message.retry(delaySeconds=60)
        return False
