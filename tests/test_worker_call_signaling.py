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
    from datetime import datetime, timedelta, timezone

    room = {
        "id": "a" * 32,
        "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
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
    from datetime import datetime, timedelta, timezone

    room = {
        "id": "b" * 32,
        "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
    }
    ticket = asyncio.run(_issue_call_ticket("customer-456", room, env))
    body, signature = ticket.split(".", 1)
    tampered = body + "." + ("A" * len(signature))
    assert asyncio.run(worker._verify_call_ticket(tampered, env)) is None
    assert asyncio.run(worker._verify_call_ticket(ticket, SimpleNamespace())) is None


class FakeStorage:
    def __init__(self):
        self.values = {}
        self.alarm_deleted = False
        self.alarm_timestamp = None

    async def get(self, key):
        return self.values.get(key)

    async def put(self, key, value):
        self.values[key] = value

    async def delete(self, key):
        self.values.pop(key, None)

    async def setAlarm(self, timestamp):
        self.alarm_timestamp = timestamp

    async def deleteAlarm(self):
        self.alarm_deleted = True


class FakeSocket:
    def __init__(self, attachment):
        self.attachment = dict(attachment)
        self.sent = []
        self.closed = None

    def deserializeAttachment(self):
        return dict(self.attachment)

    def serializeAttachment(self, value):
        self.attachment = dict(value)

    def send(self, value):
        self.sent.append(value)

    def close(self, code=1000, reason=""):
        self.closed = (code, reason)


class FakeContext:
    def __init__(self):
        self.storage = FakeStorage()
        self.sockets = []

    def get_websockets(self):
        return self.sockets


def test_durable_object_authenticates_both_participants_and_relays_offer(monkeypatch):
    worker = load_worker_module(monkeypatch)
    from datetime import datetime, timedelta, timezone

    class FakeCallDB:
        def __init__(self):
            self.calls = []

        async def run(self, sql, params=()):
            self.calls.append((sql, params))
            return {"changes": 1}

    fake_db = FakeCallDB()
    monkeypatch.setattr(worker, "D1Store", lambda binding: fake_db)
    env = SimpleNamespace(
        JWT_SECRET="test-call-signing-secret-that-is-long-enough",
        DB=object(),
    )
    ctx = FakeContext()
    room_id = "c" * 32
    expires = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
    ctx.storage.values["room:" + room_id] = {
        "caller_account_id": "caller",
        "callee_account_id": "callee",
        "expires_at": expires,
    }
    caller = FakeSocket({"room_id": room_id, "authenticated": False, "message_times": []})
    callee = FakeSocket({"room_id": room_id, "authenticated": False, "message_times": []})
    ctx.sockets = [caller, callee]
    durable = worker.CallRoomDurableObject(ctx, env)
    caller_ticket = asyncio.run(_issue_call_ticket(
        "caller", {"id": room_id, "expires_at": expires}, env
    ))
    callee_ticket = asyncio.run(_issue_call_ticket(
        "callee", {"id": room_id, "expires_at": expires}, env
    ))

    asyncio.run(durable.webSocketMessage(
        caller, __import__("json").dumps({"type": "auth", "ticket": caller_ticket})
    ))
    asyncio.run(durable.webSocketMessage(
        callee, __import__("json").dumps({"type": "auth", "ticket": callee_ticket})
    ))
    assert caller.attachment["authenticated"] is True
    assert callee.attachment["authenticated"] is True
    assert ctx.storage.alarm_timestamp is not None
    assert len(fake_db.calls) == 1
    assert "SET started_at=COALESCE(started_at,?)" in fake_db.calls[0][0]
    assert fake_db.calls[0][1][1] == room_id

    offer = {"type": "offer", "to": "callee", "payload": {"sdp": "offer-sdp"}}
    asyncio.run(durable.webSocketMessage(caller, __import__("json").dumps(offer)))
    delivered = __import__("json").loads(callee.sent[-1])
    assert delivered == {
        "type": "offer", "from": "caller", "payload": {"sdp": "offer-sdp"}
    }


def test_durable_object_rejects_intruder_and_reused_ticket(monkeypatch):
    worker = load_worker_module(monkeypatch)
    from datetime import datetime, timedelta, timezone

    class FakeCallDB:
        async def run(self, sql, params=()):
            return {"changes": 1}

    monkeypatch.setattr(worker, "D1Store", lambda binding: FakeCallDB())
    env = SimpleNamespace(
        JWT_SECRET="test-call-signing-secret-that-is-long-enough",
        DB=object(),
    )
    ctx = FakeContext()
    room_id = "d" * 32
    expires = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
    ctx.storage.values["room:" + room_id] = {
        "caller_account_id": "caller", "callee_account_id": "callee",
        "expires_at": expires,
    }
    durable = worker.CallRoomDurableObject(ctx, env)
    intruder = FakeSocket({"room_id": room_id, "authenticated": False})
    ctx.sockets = [intruder]
    intruder_ticket = asyncio.run(_issue_call_ticket(
        "intruder", {"id": room_id, "expires_at": expires}, env
    ))
    asyncio.run(durable.webSocketMessage(
        intruder, __import__("json").dumps({"type": "auth", "ticket": intruder_ticket})
    ))
    assert intruder.closed[0] == 1008

    replay_ticket = asyncio.run(_issue_call_ticket(
        "caller", {"id": room_id, "expires_at": expires}, env
    ))
    first = FakeSocket({"room_id": room_id, "authenticated": False})
    ctx.sockets = [first]
    asyncio.run(durable.webSocketMessage(
        first, __import__("json").dumps({"type": "auth", "ticket": replay_ticket})
    ))
    ctx.sockets = []
    replay = FakeSocket({"room_id": room_id, "authenticated": False})
    ctx.sockets = [replay]
    asyncio.run(durable.webSocketMessage(
        replay, __import__("json").dumps({"type": "auth", "ticket": replay_ticket})
    ))
    assert replay.closed[0] == 1008


def test_durable_object_alarm_closes_unauthenticated_connections(monkeypatch):
    worker = load_worker_module(monkeypatch)
    ctx = FakeContext()
    socket = FakeSocket({"room_id": "e" * 32, "authenticated": False})
    ctx.sockets = [socket]
    durable = worker.CallRoomDurableObject(ctx, SimpleNamespace())
    asyncio.run(durable.alarm())
    assert socket.closed == (1008, "Authentication timeout")


def test_durable_object_queues_initial_offer_until_other_participant_joins(monkeypatch):
    worker = load_worker_module(monkeypatch)
    from datetime import datetime, timedelta, timezone

    class FakeCallDB:
        async def run(self, sql, params=()):
            return {"changes": 1}

    monkeypatch.setattr(worker, "D1Store", lambda binding: FakeCallDB())
    env = SimpleNamespace(
        JWT_SECRET="test-call-signing-secret-that-is-long-enough",
        DB=object(),
    )
    ctx = FakeContext()
    room_id = "f" * 32
    expires = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
    ctx.storage.values["room:" + room_id] = {
        "caller_account_id": "caller", "callee_account_id": "callee",
        "expires_at": expires,
    }
    caller = FakeSocket({"room_id": room_id, "authenticated": False, "message_times": []})
    ctx.sockets = [caller]
    durable = worker.CallRoomDurableObject(ctx, env)
    caller_ticket = asyncio.run(_issue_call_ticket(
        "caller", {"id": room_id, "expires_at": expires}, env
    ))
    callee_ticket = asyncio.run(_issue_call_ticket(
        "callee", {"id": room_id, "expires_at": expires}, env
    ))
    asyncio.run(durable.webSocketMessage(
        caller, __import__("json").dumps({"type": "auth", "ticket": caller_ticket})
    ))
    offer = {"type": "offer", "to": "callee", "payload": {"sdp": "early-offer"}}
    asyncio.run(durable.webSocketMessage(caller, __import__("json").dumps(offer)))
    assert ctx.storage.values["pending:" + room_id + ":callee"][0]["type"] == "offer"

    callee = FakeSocket({"room_id": room_id, "authenticated": False, "message_times": []})
    ctx.sockets.append(callee)
    asyncio.run(durable.webSocketMessage(
        callee, __import__("json").dumps({"type": "auth", "ticket": callee_ticket})
    ))
    delivered = [__import__("json").loads(item) for item in callee.sent]
    assert delivered[0]["type"] == "ready"
    assert delivered[1] == {"type": "offer", "from": "caller", "payload": {"sdp": "early-offer"}}
    assert "pending:" + room_id + ":callee" not in ctx.storage.values
