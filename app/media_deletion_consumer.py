"""Cloudflare Queue consumer logic for durable private-media deletion."""
from .d1_media_repository import D1MediaRepository
from .cloudflare_media_storage import KVPrivateStorage
from .private_media_storage import R2PrivateStorage


def _storage(env_or_binding):
    r2 = getattr(env_or_binding, "R2_MEDIA", None)
    if r2 is not None:
        return R2PrivateStorage(r2)
    kv = getattr(env_or_binding, "MEDIA_KV", None)
    return KVPrivateStorage(kv if kv is not None else env_or_binding)


async def process_deletion_message(message, d1_binding, env) -> bool:
    """Return True only after deletion is confirmed or already completed."""
    body = message.body
    # Convert JavaScript proxies before checking their Python type. A JS string
    # proxy becomes a Python str only after to_py(), and must then be JSON-decoded.
    converter = getattr(body, "to_py", None)
    if callable(converter):
        body = converter()

    # Queue payloads are published as plain JSON text to avoid implicit
    # Python-to-JS object conversion differences between runtimes.
    if isinstance(body, bytes):
        body = body.decode("utf-8", errors="replace")
    if isinstance(body, str):
        try:
            import json
            body = json.loads(body)
        except (TypeError, ValueError):
            body = None

    if isinstance(body, dict):
        media_id = body.get("media_id")
    else:
        media_id = getattr(body, "media_id", None)
    if not isinstance(media_id, str) or not media_id:
        # Invalid queue payloads must not be retried forever.
        message.ack()
        return False

    repository = D1MediaRepository(d1_binding)
    storage = _storage(env)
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
