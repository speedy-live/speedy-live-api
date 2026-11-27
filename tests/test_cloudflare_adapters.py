import pytest

from app.cloudflare_d1 import D1Store
from app.cloudflare_media_storage import R2PrivateStorage


class FakeStatement:
    def __init__(self, sql, calls):
        self.sql = sql
        self.calls = calls
        self.params = ()

    def bind(self, *params):
        self.params = params
        return self

    async def first(self):
        self.calls.append(("first", self.sql, self.params))
        return {"id": "one", "role": "customer"}

    async def all(self):
        self.calls.append(("all", self.sql, self.params))
        return {"results": [{"id": "one"}, {"id": "two"}]}

    async def run(self):
        self.calls.append(("run", self.sql, self.params))
        return {"success": True, "meta": {"changes": 1}}


class FakeD1:
    def __init__(self):
        self.calls = []

    def prepare(self, sql):
        return FakeStatement(sql, self.calls)

    async def batch(self, statements):
        self.calls.append(("batch", len(statements)))
        return [{"success": True, "meta": {"changes": 1}} for _ in statements]


class FakeR2Object:
    async def arrayBuffer(self):
        return b"private-photo-bytes"


class FakeR2:
    def __init__(self):
        self.objects = {}
        self.calls = []

    async def put(self, key, data, **kwargs):
        self.calls.append(("put", key, kwargs))
        self.objects[key] = data

    async def get(self, key):
        self.calls.append(("get", key))
        return FakeR2Object() if key in self.objects else None

    async def delete(self, key):
        self.calls.append(("delete", key))
        self.objects.pop(key, None)


@pytest.mark.asyncio
async def test_d1_adapter_binds_parameters_and_normalizes_results():
    raw = FakeD1()
    db = D1Store(raw)
    row = await db.first("SELECT * FROM accounts WHERE id=?", ("account-1",))
    assert row == {"id": "one", "role": "customer"}
    rows = await db.all("SELECT * FROM accounts WHERE role=?", ("customer",))
    assert rows == [{"id": "one"}, {"id": "two"}]
    result = await db.run("DELETE FROM sessions WHERE id=?", ("session-1",))
    assert result == {"changes": 1}
    batch = await db.batch([("DELETE FROM x WHERE id=?", ("x",)), ("DELETE FROM y WHERE id=?", ("y",))])
    assert batch == [{"changes": 1}, {"changes": 1}]
    assert raw.calls[0] == ("first", "SELECT * FROM accounts WHERE id=?", ("account-1",))


@pytest.mark.asyncio
async def test_d1_adapter_rejects_missing_binding():
    with pytest.raises(RuntimeError):
        D1Store(None)


@pytest.mark.asyncio
async def test_r2_adapter_put_get_delete_private_object():
    raw = FakeR2()
    storage = R2PrivateStorage(raw)
    await storage.put("aa/photo.bin", b"private-photo-bytes", "image/png")
    assert await storage.get("aa/photo.bin") == b"private-photo-bytes"
    await storage.delete("aa/photo.bin")
    assert "aa/photo.bin" not in raw.objects


@pytest.mark.asyncio
async def test_r2_adapter_rejects_unsafe_keys_and_missing_objects():
    storage = R2PrivateStorage(FakeR2())
    for key in ("../secret", "/absolute", "aa/../secret"):
        with pytest.raises(ValueError):
            await storage.get(key)
    with pytest.raises(FileNotFoundError):
        await storage.get("missing/photo.bin")
    with pytest.raises(RuntimeError):
        R2PrivateStorage(None)
