import pytest

from app.cloudflare_media_storage import KVPrivateStorage, MAX_KV_VALUE_BYTES


class FakeKV:
    def __init__(self):
        self.values = {}

    async def put(self, key, value):
        self.values[key] = value

    async def get(self, key):
        return self.values.get(key)

    async def delete(self, key):
        self.values.pop(key, None)


@pytest.mark.asyncio
async def test_kv_storage_round_trips_private_binary_data():
    namespace = FakeKV()
    storage = KVPrivateStorage(namespace)
    original = bytes(range(256)) * 20
    await storage.put("ab/photo.bin", original, "image/jpeg")
    assert await storage.get("ab/photo.bin") == original
    await storage.delete("ab/photo.bin")
    with pytest.raises(FileNotFoundError):
        await storage.get("ab/photo.bin")


@pytest.mark.asyncio
async def test_kv_storage_converts_javascript_string_proxy():
    class ProxyString:
        def to_py(self):
            return "aGVsbG8="

    namespace = FakeKV()
    namespace.values["aa/test.bin"] = ProxyString()
    assert await KVPrivateStorage(namespace).get("aa/test.bin") == b"hello"


@pytest.mark.asyncio
async def test_kv_storage_rejects_oversized_values_before_write():
    class NoWriteKV(FakeKV):
        async def put(self, key, value):
            raise AssertionError("oversized media must not be written")

    storage = KVPrivateStorage(NoWriteKV())
    with pytest.raises(ValueError, match="too large"):
        await storage.put("aa/large.bin", b"x" * MAX_KV_VALUE_BYTES, "image/jpeg")


@pytest.mark.asyncio
async def test_kv_storage_rejects_path_traversal_keys():
    with pytest.raises(ValueError, match="Invalid"):
        await KVPrivateStorage(FakeKV()).get("../private/photo.bin")
