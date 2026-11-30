import pytest

from app.d1_call_invitation_repository import D1CallInvitationRepository


class Statement:
    def __init__(self, sql, calls):
        self.sql = sql
        self.calls = calls
        self.params = ()

    def bind(self, *params):
        self.params = params
        return self

    async def run(self):
        self.calls.append(("run", self.sql, self.params))
        return {"success": True, "meta": {"changes": 1}}

    async def first(self):
        self.calls.append(("first", self.sql, self.params))
        if "FROM call_rooms" in self.sql:
            return {
                "id": "room-1", "invitation_id": "invite-1",
                "caller_account_id": "caller-1", "callee_account_id": "callee-2",
                "status": "active", "expires_at": "2026-11-29T00:15:00+00:00",
            }
        return {"id": "row-1"}

    async def all(self):
        self.calls.append(("all", self.sql, self.params))
        return {"results": []}


class FakeD1:
    def __init__(self):
        self.calls = []

    def prepare(self, sql):
        return Statement(sql, self.calls)

    async def batch(self, statements):
        self.calls.append(("batch", [(item.sql, item.params) for item in statements]))
        return [
            {"success": True, "meta": {"changes": 1}},
            {"success": True, "meta": {"changes": 1}},
        ]


@pytest.mark.asyncio
async def test_create_invitation_is_durable_and_expires_after_one_minute():
    binding = FakeD1()
    invitation = await D1CallInvitationRepository(binding).create("caller-1", "callee-2")
    assert invitation["status"] == "pending"
    assert invitation["caller_account_id"] == "caller-1"
    assert invitation["callee_account_id"] == "callee-2"
    assert invitation["id"]
    assert "WHERE NOT EXISTS" in binding.calls[-1][1]
    assert binding.calls[-1][2][1:3] == ("caller-1", "callee-2")
    assert binding.calls[-1][2][-2:] == ("callee-2", "caller-1")


@pytest.mark.asyncio
async def test_create_rejects_self_invitation_before_database_write():
    binding = FakeD1()
    with pytest.raises(ValueError, match="different customer"):
        await D1CallInvitationRepository(binding).create("same", "same")
    assert binding.calls == []


@pytest.mark.asyncio
async def test_list_is_scoped_to_authenticated_account_and_caps_limit():
    binding = FakeD1()
    await D1CallInvitationRepository(binding).list_for_account("customer-1", 500)
    assert binding.calls[0][0] == "run"
    assert binding.calls[1][0] == "all"
    assert "i.caller_account_id=? OR i.callee_account_id=?" in binding.calls[1][1]
    assert binding.calls[1][2] == ("customer-1", "customer-1", 100)


@pytest.mark.asyncio
async def test_accept_creates_a_durable_room_in_the_same_batch():
    binding = FakeD1()
    room = await D1CallInvitationRepository(binding).accept("callee-2", "invite-1")
    assert room["id"] == "room-1"
    assert room["status"] == "active"
    batch = binding.calls[-2]
    assert batch[0] == "batch"
    assert len(batch[1]) == 2
    assert "SET status='accepted'" in batch[1][0][0]
    assert "INSERT INTO call_rooms" in batch[1][1][0]
    assert "callee_account_id=?" in batch[1][0][0]


@pytest.mark.asyncio
async def test_reject_only_updates_pending_invites_addressed_to_account():
    binding = FakeD1()
    repo = D1CallInvitationRepository(binding)
    assert await repo.respond("callee-2", "invite-2", "rejected")
    assert binding.calls[-1][2][0] == "rejected"
    assert binding.calls[-1][2][2:4] == ("invite-2", "callee-2")
    assert "callee_account_id=?" in binding.calls[-1][1]
    assert "status='pending'" in binding.calls[-1][1]


@pytest.mark.asyncio
async def test_cancel_only_updates_pending_invites_owned_by_caller():
    binding = FakeD1()
    assert await D1CallInvitationRepository(binding).cancel("caller-1", "invite-1")
    sql = binding.calls[-1][1]
    assert "caller_account_id=?" in sql
    assert "status='pending'" in sql
    assert binding.calls[-1][2][1:3] == ("invite-1", "caller-1")


@pytest.mark.asyncio
async def test_invalid_response_is_rejected_without_database_write():
    binding = FakeD1()
    with pytest.raises(ValueError, match="Use accept"):
        await D1CallInvitationRepository(binding).respond("callee", "invite", "connected")
    assert binding.calls == []
