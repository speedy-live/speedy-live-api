-- Call lifecycle metadata and explicit per-participant recording consent.
-- This does not enable media recording; it only records consent state for a future
-- consent-gated recording pipeline.
ALTER TABLE call_rooms ADD COLUMN started_at TEXT;
ALTER TABLE call_rooms ADD COLUMN ended_at TEXT;

CREATE TABLE IF NOT EXISTS call_recording_consents (
    room_id TEXT NOT NULL REFERENCES call_rooms(id) ON DELETE CASCADE,
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    consented INTEGER NOT NULL CHECK(consented IN (0,1)),
    updated_at TEXT NOT NULL,
    PRIMARY KEY(room_id, account_id)
);
CREATE INDEX IF NOT EXISTS idx_call_recording_consents_room
    ON call_recording_consents(room_id, consented);

-- Existing accepted rooms predate the explicit lifecycle column.
UPDATE call_rooms SET started_at=created_at WHERE started_at IS NULL;

CREATE TRIGGER IF NOT EXISTS trg_call_recording_consent_participant_insert
BEFORE INSERT ON call_recording_consents
FOR EACH ROW
WHEN NOT EXISTS (
    SELECT 1 FROM call_rooms
    WHERE id=NEW.room_id
      AND (caller_account_id=NEW.account_id OR callee_account_id=NEW.account_id)
)
BEGIN
    SELECT RAISE(ABORT, 'recording consent must belong to a call participant');
END;

CREATE TRIGGER IF NOT EXISTS trg_call_recording_consent_participant_update
BEFORE UPDATE OF room_id,account_id ON call_recording_consents
FOR EACH ROW
WHEN NOT EXISTS (
    SELECT 1 FROM call_rooms
    WHERE id=NEW.room_id
      AND (caller_account_id=NEW.account_id OR callee_account_id=NEW.account_id)
)
BEGIN
    SELECT RAISE(ABORT, 'recording consent must belong to a call participant');
END;
