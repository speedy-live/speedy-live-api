-- Durable customer-to-customer call invitations. Media rooms are created only
-- after acceptance and a separately configured signaling service is available.
CREATE TABLE IF NOT EXISTS call_invitations (
    id TEXT PRIMARY KEY,
    caller_account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    callee_account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK(status IN ('pending','accepted','rejected','cancelled','expired')),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    responded_at TEXT,
    CHECK(caller_account_id <> callee_account_id)
);
CREATE INDEX IF NOT EXISTS idx_call_invitations_caller
    ON call_invitations(caller_account_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_call_invitations_callee
    ON call_invitations(callee_account_id, status, created_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS idx_call_invitation_pending_pair
    ON call_invitations(
      CASE WHEN caller_account_id < callee_account_id THEN caller_account_id ELSE callee_account_id END,
      CASE WHEN caller_account_id < callee_account_id THEN callee_account_id ELSE caller_account_id END
    ) WHERE status='pending';
