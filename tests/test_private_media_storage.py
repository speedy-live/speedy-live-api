import pytest

from app.private_media_storage import R2PrivateStorage, private_storage
from app.cloudflare_media_storage import KVPrivateStorage


class FakeR2Object:
    def __init__(self, value):
        self.value = value

    async def arrayBuffer(self):
        return self.value


class FakeR2:
    def __init__(self):
        self.values = {}
        self.put_options = None

    async def put(self, key, value, **options):
        self.values[key] = bytes(value)
        self.put_options = options

    async def get(self, key):
        value = self.values.get(key)
        return FakeR2Object(value) if value is not None else None

    async def delete(self, key):
        self.values.pop(key, None)


def test_private_storage_prefers_r2_and_falls_back_to_kv():
    r2 = FakeR2()
    kv = object()
    env = type("Env", (), {"R2_MEDIA": r2, "MEDIA_KV": kv})()
    assert isinstance(private_storage(env), R2PrivateStorage)

    fallback = private_storage(type("Env", (), {"R2_MEDIA": None, "MEDIA_KV": kv})())
    assert isinstance(fallback, KVPrivateStorage)


@pytest.mark.asyncio
async def test_r2_private_storage_round_trip_and_private_metadata():
    bucket = FakeR2()
    storage = R2PrivateStorage(bucket)
    payload = b"private-image-bytes"
    await storage.put("customer-assets/a1/photo.png", payload, "image/png")
    assert await storage.get("customer-assets/a1/photo.png") == payload
    assert bucket.put_options["httpMetadata"]["contentType"] == "image/png"
    assert bucket.put_options["httpMetadata"]["cacheControl"] == "private, no-store"
    await storage.delete("customer-assets/a1/photo.png")
    with pytest.raises(FileNotFoundError):
        await storage.get("customer-assets/a1/photo.png")


@pytest.mark.asyncio
async def test_r2_private_storage_rejects_invalid_keys():
    storage = R2PrivateStorage(FakeR2())
    with pytest.raises(ValueError):
        await storage.put("../outside.png", b"x", "image/png")
