"""Small async adapter for the Cloudflare D1 binding.

The adapter deliberately accepts the binding as an argument. It has no global
binding state, so concurrent Worker requests cannot accidentally share a DB.
"""
from typing import Any, Iterable


def _plain(value):
    """Convert Pyodide JavaScript proxies into ordinary Python values."""
    if value is None:
        return None
    converter = getattr(value, "to_py", None)
    if callable(converter):
        value = converter()
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if hasattr(value, "items"):
        return {key: _plain(item) for key, item in value.items()}
    return value


class D1Store:
    def __init__(self, binding: Any):
        if binding is None:
            raise RuntimeError("Cloudflare D1 binding DB is unavailable")
        self._db = binding

    async def first(self, sql: str, params: Iterable[Any] = ()):
        statement = self._db.prepare(sql)
        values = tuple(params)
        if values:
            statement = statement.bind(*values)
        row = await statement.first()
        return _plain(row) if row is not None else None

    async def all(self, sql: str, params: Iterable[Any] = ()) -> list[dict]:
        statement = self._db.prepare(sql)
        values = tuple(params)
        if values:
            statement = statement.bind(*values)
        result = _plain(await statement.all())
        rows = result.get("results", []) if isinstance(result, dict) else result.results
        return [_plain(row) for row in (rows or [])]

    async def run(self, sql: str, params: Iterable[Any] = ()) -> dict:
        statement = self._db.prepare(sql)
        values = tuple(params)
        if values:
            statement = statement.bind(*values)
        result = _plain(await statement.run())
        success = result.get("success") if isinstance(result, dict) else result.success
        if success is False:
            raise RuntimeError("D1 statement failed")
        meta = result.get("meta", {}) if isinstance(result, dict) else result.meta
        changes = meta.get("changes", 0) if isinstance(meta, dict) else meta.changes
        return {"changes": int(changes or 0)}

    async def batch(self, statements: list[tuple[str, Iterable[Any]]]) -> list[dict]:
        """Execute prepared statements using D1 batch (transactional semantics)."""
        prepared = []
        for sql, params in statements:
            statement = self._db.prepare(sql)
            values = tuple(params)
            if values:
                statement = statement.bind(*values)
            prepared.append(statement)
        if not prepared:
            return []
        result = _plain(await self._db.batch(prepared))
        normalized = []
        for item in result:
            success = item.get("success") if isinstance(item, dict) else item.success
            if success is False:
                raise RuntimeError("D1 batch statement failed")
            meta = item.get("meta", {}) if isinstance(item, dict) else item.meta
            changes = meta.get("changes", 0) if isinstance(meta, dict) else meta.changes
            normalized.append({"changes": int(changes or 0)})
        return normalized
