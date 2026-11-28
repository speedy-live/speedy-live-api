"""Private Cloudflare KV media adapter for capped staging photo storage.

KV is used only because the staging account does not currently have R2.
It is not a production object-storage substitute. Keys are opaque and
server-generated; values are base64 encoded to keep the Python/JS binding
interop predictable.
"""
import base64
import binascii
from typing import Any

MAX_KV_VALUE_BYTES = 25 * 1024 * 1024


def _validate_key(key: str) -> None:
    if not isinstance(key, str) or not key or key.startswith("/") or ".." in key.split("/"):
        raise ValueError("Invalid private media key")


def _python_string(value: Any) -> str:
    converter = getattr(value, "to_py", None)
    if callable(converter):
        value = converter()
    if not isinstance(value, str):
        raise TypeError("Cloudflare KV returned a non-text media value")
    return value


class KVPrivateStorage:
    def __init__(self, namespace: Any):
        if namespace is None:
            raise RuntimeError("Cloudflare KV binding MEDIA_KV is unavailable")
        self._namespace = namespace

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        _validate_key(key)
        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise TypeError("Private media data must be bytes")
        encoded = base64.b64encode(bytes(data)).decode("ascii")
        if len(encoded.encode("utf-8")) > MAX_KV_VALUE_BYTES:
            raise ValueError("Photo is too large for the staging KV media limit")
        # Content type is retained in D1 metadata; KV stores only opaque bytes.
        await self._namespace.put(key, encoded)

    async def get(self, key: str) -> bytes:
        _validate_key(key)
        value = await self._namespace.get(key)
        if value is None:
            raise FileNotFoundError("Private media object not found")
        encoded = _python_string(value)
        try:
            return base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("Stored private media value is corrupted") from exc

    async def delete(self, key: str) -> None:
        _validate_key(key)
        await self._namespace.delete(key)
