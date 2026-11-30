import sqlite3
from pathlib import Path

import pytest


def test_processing_jobs_migration_enforces_owner_and_terminal_output_rules():
    connection = sqlite3.connect(":memory:")
    connection.execute("PRAGMA foreign_keys = ON")
    for name in ("0001_initial.sql", "0002_photo_identities.sql", "0003_processing_jobs.sql", "0004_call_invitations.sql"):
        connection.executescript((Path("migrations") / name).read_text())

    connection.execute(
        """INSERT INTO accounts
           (id,email,password_hash,password_salt,role,is_verified,is_active,created_at)
           VALUES('c1','c1@example.test','hash','salt','customer',1,1,'2026-01-01T00:00:00Z')"""
    )
    connection.execute(
        """INSERT INTO accounts
           (id,email,password_hash,password_salt,role,is_verified,is_active,created_at)
           VALUES('c2','c2@example.test','hash','salt','customer',1,1,'2026-01-01T00:00:00Z')"""
    )
    connection.execute(
        """INSERT INTO media_assets
           (id,account_id,storage_key,original_filename,mime_type,byte_size,sha256,created_at)
           VALUES('m1','c1','private/m1','photo.png','image/png',100,?,?)""",
        ("a" * 64, "2026-01-01T00:00:00Z"),
    )
    connection.execute(
        """INSERT INTO photo_identities(id,account_id,manifest_json,consent_version,created_at)
           VALUES('i1','c1','{}','v1','2026-01-01T00:00:00Z')"""
    )
    connection.execute(
        """INSERT INTO processing_jobs
           (id,account_id,source_media_id,identity_id,mode,status,progress,stage,created_at,updated_at)
           VALUES('j1','c1','m1','i1','photo','queued',0,'queued','2026-01-01T00:00:00Z','2026-01-01T00:00:00Z')"""
    )
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            """INSERT INTO processing_jobs
               (id,account_id,source_media_id,identity_id,mode,status,progress,stage,result_storage_key,
                result_mime_type,result_byte_size,created_at,updated_at)
               VALUES('j2','c1','m1','i1','photo','completed',100,'done',NULL,NULL,NULL,
                      '2026-01-01T00:00:00Z','2026-01-01T00:00:00Z')"""
        )
    with pytest.raises(sqlite3.IntegrityError, match="job owner"):
        connection.execute(
            """INSERT INTO processing_jobs
               (id,account_id,source_media_id,identity_id,mode,status,progress,stage,created_at,updated_at)
               VALUES('j3','c2','m1','i1','photo','queued',0,'queued',
                      '2026-01-01T00:00:00Z','2026-01-01T00:00:00Z')"""
        )
    connection.close()


def test_call_invitation_migration_enforces_distinct_accounts_and_pending_pair_uniqueness():
    connection = sqlite3.connect(":memory:")
    connection.execute("PRAGMA foreign_keys = ON")
    for name in ("0001_initial.sql", "0002_photo_identities.sql", "0003_processing_jobs.sql", "0004_call_invitations.sql"):
        connection.executescript((Path("migrations") / name).read_text())

    for account_id in ("caller", "callee"):
        connection.execute(
            """INSERT INTO accounts
               (id,email,password_hash,password_salt,role,is_verified,is_active,created_at)
               VALUES(?,?, 'hash','salt','customer',1,1,'2026-01-01T00:00:00Z')""",
            (account_id, account_id + "@example.test"),
        )

    connection.execute(
        """INSERT INTO call_invitations
           (id,caller_account_id,callee_account_id,status,created_at,expires_at)
           VALUES('invite-1','caller','callee','pending','2026-01-01T00:00:00Z','2026-01-01T00:01:00Z')"""
    )
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            """INSERT INTO call_invitations
               (id,caller_account_id,callee_account_id,status,created_at,expires_at)
               VALUES('invite-2','callee','caller','pending','2026-01-01T00:00:00Z','2026-01-01T00:01:00Z')"""
        )
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            """INSERT INTO call_invitations
               (id,caller_account_id,callee_account_id,status,created_at,expires_at)
               VALUES('invite-3','caller','caller','pending','2026-01-01T00:00:00Z','2026-01-01T00:01:00Z')"""
        )
    with pytest.raises(sqlite3.IntegrityError, match="accepted invitation"):
        connection.execute(
            """INSERT INTO call_rooms
               (id,invitation_id,caller_account_id,callee_account_id,status,created_at,expires_at)
               VALUES('room-pending','invite-1','caller','callee','active',
                      '2026-01-01T00:00:00Z','2026-01-01T00:15:00Z')"""
        )
    connection.execute("UPDATE call_invitations SET status='accepted' WHERE id='invite-1'")
    connection.execute(
        """INSERT INTO call_rooms
           (id,invitation_id,caller_account_id,callee_account_id,status,created_at,expires_at)
           VALUES('room-1','invite-1','caller','callee','active',
                  '2026-01-01T00:00:00Z','2026-01-01T00:15:00Z')"""
    )
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            """INSERT INTO call_rooms
               (id,invitation_id,caller_account_id,callee_account_id,status,created_at,expires_at)
               VALUES('room-2','invite-1','caller','callee','active',
                      '2026-01-01T00:00:00Z','2026-01-01T00:15:00Z')"""
        )
    connection.close()
