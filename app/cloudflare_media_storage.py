"""Private Cloudflare R2 object adapter.

Only opaque, server-generated storage keys should be passed to this module.
Never expose the bucket binding or object keys to customer-facing clients.
"""
from typing import Any


class R2PrivateStorage:
    def __init__(self, bucket: Any):
        if bucket is None:
            raise RuntimeError("Cloudflare R2 binding MEDIA is unavailable")
        self._bucket = bucket

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        if not key or key.startswith("/") or ".." in key.split("/"):
            raise ValueError("Invalid private media key")
        await self._bucket.put(
            key,
            data,
            httpMetadata={"contentType": content_type},
            customMetadata={"visibility": "private"},
        )

    async def get(self, key: str) -> bytes:
        if not key or key.startswith("/") or ".." in key.split("/"):
            raise ValueError("Invalid private media key")
        obj = await self._bucket.get(key)
        if obj is None or not hasattr(obj, "arrayBuffer"):
            raise FileNotFoundError("Private media object not found")
        buffer = await obj.arrayBuffer()
        if isinstance(buffer, (bytes, bytearray, memoryview)):
            return bytes(buffer)
        try:
            from js import Uint8Array
            return bytes(Uint8Array.new(buffer).to_py())
        except Exception:
            return bytes(buffer)

    async def delete(self, key: str) -> None:
        if not key or key.startswith("/") or ".." in key.split("/"):
            raise ValueError("Invalid private media key")
        await self._bucket.delete(key)
