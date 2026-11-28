"""Cloudflare Queue consumer logic for durable private-media deletion."""
from .d1_media_repository import D1MediaRepository
from .cloudflare_media_storage import R2PrivateStorage


async def process_deletion_message(message, d1_binding, r2_binding) -> bool:
    """Return True only after deletion is confirmed or already completed."""
    body = message.body
    # Queue payloads are sent as JSON text to avoid implicit Python-to-JS
    # object conversion differences between local Wrangler and Workers.
    if isinstance(body, str):
        try:
            import json
            body = json.loads(body)
        except (TypeError, ValueError):
            body = None

    # Accept JavaScript proxies too, for compatibility with messages already
    # published by earlier staging builds.
    converter = getattr(body, "to_py", None)
    if callable(converter):
        body = converter()
    if isinstance(body, dict):
        media_id = body.get("media_id")
    else:
        media_id = getattr(body, "media_id", None)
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
