-- Durable customer-to-customer call invitations.
-- This is invitation state only; it does not establish a media connection.
CREATE TABLE IF NOT EXISTS call_invitations (
    id TEXT PRIMARY KEY,
    caller_account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    recipient_account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    call_type TEXT NOT NULL CHECK(call_type IN ('audio','video')),
    status TEXT NOT NULL CHECK(status IN ('pending','accepted','rejected','cancelled','expired')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    responded_at TEXT,
    CHECK(caller_account_id <> recipient_account_id)
);
CREATE INDEX IF NOT EXISTS idx_call_invites_recipient_status
    ON call_invitations(recipient_account_id, status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_call_invites_caller_status
    ON call_invitations(caller_account_id, status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_call_invites_expiry
    ON call_invitations(status, expires_at);
