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

-- A room exists only after the callee accepts an invitation. Signaling sockets
-- are coordinated by the Cloudflare Durable Object named with this room ID.
CREATE TABLE IF NOT EXISTS call_rooms (
    id TEXT PRIMARY KEY,
    invitation_id TEXT NOT NULL UNIQUE REFERENCES call_invitations(id) ON DELETE CASCADE,
    caller_account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    callee_account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK(status IN ('active','ended','expired')),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    CHECK(caller_account_id <> callee_account_id)
);
CREATE INDEX IF NOT EXISTS idx_call_rooms_expiry
    ON call_rooms(status, expires_at);

CREATE TRIGGER IF NOT EXISTS trg_call_rooms_require_accepted_invitation
BEFORE INSERT ON call_rooms
FOR EACH ROW
WHEN NOT EXISTS (
    SELECT 1 FROM call_invitations
    WHERE id=NEW.invitation_id
      AND status='accepted'
      AND caller_account_id=NEW.caller_account_id
      AND callee_account_id=NEW.callee_account_id
)
BEGIN
    SELECT RAISE(ABORT, 'call room requires the matching accepted invitation');
END;
