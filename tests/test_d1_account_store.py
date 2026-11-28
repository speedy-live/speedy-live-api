import pytest

from app.d1_account_store import D1AccountStore


class Statement:
    def __init__(self, sql, calls):
        self.sql, self.calls, self.params = sql, calls, ()

    def bind(self, *params):
        self.params = params
        return self

    async def first(self):
        self.calls.append(("first", self.sql, self.params))
        return None

    async def all(self):
        self.calls.append(("all", self.sql, self.params))
        return {"results": []}

    async def run(self):
        self.calls.append(("run", self.sql, self.params))
        return {"success": True, "meta": {"changes": 1}}


class FakeD1:
    def __init__(self):
        self.calls = []

    def prepare(self, sql):
        return Statement(sql, self.calls)

    async def batch(self, statements):
        self.calls.append(("batch", [(s.sql, s.params) for s in statements]))
        return [{"success": True, "meta": {"changes": 1}} for _ in statements]


@pytest.mark.asyncio
async def test_d1_account_create_stores_password_hash_not_plaintext():
    binding = FakeD1()
    store = D1AccountStore(binding)
    account = await store.create("TEST@example.com", "a-long-password")
    assert account["email"] == "test@example.com"
    assert account["role"] == "customer"
    sql, params = binding.calls[-1][1], binding.calls[-1][2]
    assert "INSERT INTO accounts" in sql
    assert params[1] == "test@example.com"
    assert params[2] != "a-long-password"
    assert len(params[3]) == 64
    stored = {"password_hash": params[2], "password_salt": params[3]}
    assert await store.verify_password(stored, "a-long-password") is True
    assert await store.verify_password(stored, "incorrect-password") is False


@pytest.mark.asyncio
async def test_d1_account_email_token_is_hashed_and_single_use_conditioned():
    binding = FakeD1()
    store = D1AccountStore(binding)
    token = await store.issue_email_token("customer-1")
    assert len(token) > 30
    batch = [call for call in binding.calls if call[0] == "batch"][-1][1]
    insert_sql, insert_params = batch[1]
    assert "INSERT INTO email_tokens" in insert_sql
    assert insert_params[0] != token
    assert len(insert_params[0]) == 64

    assert await store.consume_email_token(token) is True
    consume_batch = [call for call in binding.calls if call[0] == "batch"][-1][1]
    assert "WHERE id=(SELECT account_id FROM email_tokens" in consume_batch[0][0]
    assert "expires_at>?" in consume_batch[0][0]
    assert "DELETE FROM email_tokens" in consume_batch[1][0]


@pytest.mark.asyncio
async def test_d1_account_revocation_and_login_throttle_use_bound_parameters():
    binding = FakeD1()
    store = D1AccountStore(binding)
    await store.record_login_failure("user@example.com", "192.0.2.1")
    await store.clear_login_failures("user@example.com", "192.0.2.1")
    await store.revoke_token("token-id", 1900000000)
    assert await store.token_is_revoked("token-id") is False

    # Both paths must await the async identity hash and bind the same digest.
    failure_call = next(
        call for call in binding.calls
        if call[0] == "run" and "INSERT INTO login_attempts" in call[1]
    )
    clear_call = next(
        call for call in binding.calls
        if call[0] == "run" and "DELETE FROM login_attempts" in call[1]
    )
    failure_identity = failure_call[2][0]
    clear_identity = clear_call[2][0]
    assert isinstance(failure_identity, str)
    assert len(failure_identity) == 64
    assert failure_identity == clear_identity
    assert all("?" in call[1] for call in binding.calls if call[0] in ("run", "first"))


@pytest.mark.asyncio
async def test_verification_resend_limit_is_enforced_by_one_atomic_upsert():
    binding = FakeD1()
    store = D1AccountStore(binding)
    assert await store.allow_verification_resend("customer-1") is True
    sql = binding.calls[-1][1]
    assert "ON CONFLICT(account_id) DO UPDATE" in sql
    assert "sent_count<3" in sql
    assert "last_sent_at<=?" in sql


@pytest.mark.asyncio
async def test_login_failure_counter_uses_atomic_upsert_and_expired_block_reset():
    binding = FakeD1()
    store = D1AccountStore(binding)
    await store.record_login_failure("user@example.com", "192.0.2.5")
    sql = binding.calls[-1][1]
    assert "ON CONFLICT(identity_hash) DO UPDATE" in sql
    assert "failed_count+1>=5" in sql
    assert "blocked_until<=?" in sql
