"""Private media storage adapters for capped KV staging and R2 object storage."""
import base64
import binascii
from typing import Any

from .cloudflare_media_storage import KVPrivateStorage, _validate_key, _python_string


class R2PrivateStorage:
    """Private R2 binding adapter. No public bucket or browser credentials are used."""

    def __init__(self, bucket: Any):
        if bucket is None:
            raise RuntimeError("Cloudflare R2 binding R2_MEDIA is unavailable")
        self._bucket = bucket

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        _validate_key(key)
        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise TypeError("Private media data must be bytes")
        await self._bucket.put(
            key,
            bytes(data),
            httpMetadata={"contentType": content_type, "cacheControl": "private, no-store"},
        )

    async def get(self, key: str) -> bytes:
        _validate_key(key)
        obj = await self._bucket.get(key)
        if obj is None:
            raise FileNotFoundError("Private media object not found")
        array_buffer = getattr(obj, "arrayBuffer", None)
        if callable(array_buffer):
            value = await array_buffer()
            converter = getattr(value, "to_py", None)
            if callable(converter):
                value = converter()
            return bytes(value)
        body = getattr(obj, "body", None)
        if body is None:
            raise FileNotFoundError("Private media object body is unavailable")
        reader = getattr(body, "getReader", None)
        if not callable(reader):
            raise TypeError("R2 object body does not expose a readable stream")
        chunks = []
        stream_reader = reader()
        while True:
            item = await stream_reader.read()
            done = getattr(item, "done", False)
            if done:
                break
            value = getattr(item, "value", b"")
            converter = getattr(value, "to_py", None)
            if callable(converter):
                value = converter()
            chunks.append(bytes(value))
        return b"".join(chunks)

    async def delete(self, key: str) -> None:
        _validate_key(key)
        await self._bucket.delete(key)


def private_storage(env):
    """Prefer R2 when bound; retain KV only as an explicitly capped staging fallback."""
    bucket = getattr(env, "R2_MEDIA", None)
    if bucket is not None:
        return R2PrivateStorage(bucket)
    return KVPrivateStorage(getattr(env, "MEDIA_KV", None))
