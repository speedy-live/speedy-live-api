-- Durable, customer-owned processing jobs. No inference is enabled by this schema alone.
CREATE TABLE IF NOT EXISTS processing_jobs (
    id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    source_media_id TEXT NOT NULL REFERENCES media_assets(id) ON DELETE RESTRICT,
    identity_id TEXT NOT NULL REFERENCES photo_identities(id) ON DELETE RESTRICT,
    mode TEXT NOT NULL CHECK(mode IN ('photo','face','body','movement','full')),
    status TEXT NOT NULL CHECK(status IN ('queued','processing','completed','failed','cancelled')),
    progress INTEGER NOT NULL DEFAULT 0 CHECK(progress BETWEEN 0 AND 100),
    stage TEXT NOT NULL DEFAULT 'queued',
    result_storage_key TEXT,
    result_mime_type TEXT,
    result_byte_size INTEGER,
    error_code TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT,
    cancelled_at TEXT,
    CHECK(
      (status = 'completed' AND result_storage_key IS NOT NULL AND result_mime_type IS NOT NULL AND result_byte_size > 0 AND progress = 100)
      OR
      (status <> 'completed' AND result_storage_key IS NULL AND result_mime_type IS NULL AND result_byte_size IS NULL)
    )
);
CREATE INDEX IF NOT EXISTS idx_processing_jobs_owner_created
    ON processing_jobs(account_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_processing_jobs_status_created
    ON processing_jobs(status, created_at);

-- A job's source photo and identity must belong to the same customer as the job.
CREATE TRIGGER IF NOT EXISTS trg_processing_jobs_owner_insert
BEFORE INSERT ON processing_jobs
FOR EACH ROW
WHEN
    NOT EXISTS (
        SELECT 1 FROM media_assets
        WHERE id = NEW.source_media_id AND account_id = NEW.account_id AND deleted_at IS NULL
    )
    OR NOT EXISTS (
        SELECT 1 FROM photo_identities
        WHERE id = NEW.identity_id AND account_id = NEW.account_id AND deleted_at IS NULL
    )
BEGIN
    SELECT RAISE(ABORT, 'processing job assets must belong to the job owner and be active');
END;

CREATE TRIGGER IF NOT EXISTS trg_processing_jobs_owner_update
BEFORE UPDATE OF account_id, source_media_id, identity_id ON processing_jobs
FOR EACH ROW
WHEN
    NOT EXISTS (
        SELECT 1 FROM media_assets
        WHERE id = NEW.source_media_id AND account_id = NEW.account_id AND deleted_at IS NULL
    )
    OR NOT EXISTS (
        SELECT 1 FROM photo_identities
        WHERE id = NEW.identity_id AND account_id = NEW.account_id AND deleted_at IS NULL
    )
BEGIN
    SELECT RAISE(ABORT, 'processing job assets must belong to the job owner and be active');
END;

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
