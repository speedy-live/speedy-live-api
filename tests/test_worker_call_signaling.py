import asyncio
import importlib.util
from pathlib import Path
from types import ModuleType, SimpleNamespace

from app.cloudflare_app import _issue_call_ticket


def load_worker_module(monkeypatch):
    workers = ModuleType("workers")

    class DummyWorkerEntrypoint:
        pass

    class DummyDurableObject:
        def __init__(self, ctx, env):
            self.ctx = ctx
            self.env = env

    class DummyResponse:
        def __init__(self, *args, **kwargs):
            self.args = args
            self.kwargs = kwargs

    workers.WorkerEntrypoint = DummyWorkerEntrypoint
    workers.DurableObject = DummyDurableObject
    workers.Response = DummyResponse
    workers.asgi = SimpleNamespace(fetch=None)
    monkeypatch.setitem(__import__("sys").modules, "workers", workers)

    js = ModuleType("js")
    js.WebSocketPair = SimpleNamespace(new=lambda: None)
    monkeypatch.setitem(__import__("sys").modules, "js", js)

    spec = importlib.util.spec_from_file_location(
        "speedy_live_worker_test_module", Path("worker.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_call_ticket_signature_is_shared_between_api_and_durable_object(monkeypatch):
    worker = load_worker_module(monkeypatch)
    env = SimpleNamespace(JWT_SECRET="test-call-signing-secret-that-is-long-enough")
    room = {
        "id": "a" * 32,
        "expires_at": "2026-11-30T00:00:00+00:00",
    }
    ticket = asyncio.run(_issue_call_ticket("customer-123", room, env))
    claims = asyncio.run(worker._verify_call_ticket(ticket, env))
    assert claims["sub"] == "customer-123"
    assert claims["room"] == room["id"]
    assert claims["exp"] > 0
    assert len(claims["nonce"]) >= 16


def test_call_ticket_rejects_tampering_and_an_unconfigured_secret(monkeypatch):
    worker = load_worker_module(monkeypatch)
    env = SimpleNamespace(JWT_SECRET="test-call-signing-secret-that-is-long-enough")
    room = {"id": "b" * 32, "expires_at": "2026-11-30T00:00:00+00:00"}
    ticket = asyncio.run(_issue_call_ticket("customer-456", room, env))
    body, signature = ticket.split(".", 1)
    tampered = body + "." + ("A" * len(signature))
    assert asyncio.run(worker._verify_call_ticket(tampered, env)) is None
    assert asyncio.run(worker._verify_call_ticket(ticket, SimpleNamespace())) is None
