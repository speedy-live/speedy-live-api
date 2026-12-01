import sqlite3

import pytest
from pathlib import Path


def test_initial_migration_creates_auth_media_and_deletion_schema():
    connection = sqlite3.connect(":memory:")
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(Path("migrations/0001_initial.sql").read_text())
    tables = {
        row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
    }
    assert {
        "accounts", "email_tokens", "login_attempts", "revoked_tokens",
        "verification_resend_limits", "media_assets", "media_consent_events",
        "media_deletion_queue",
    }.issubset(tables)

    connection.execute(
        """INSERT INTO accounts
           (id,email,password_hash,password_salt,role,is_verified,is_active,created_at)
           VALUES('customer-1','customer@example.test','hash','salt','customer',1,1,'2026-01-01T00:00:00+00:00')"""
    )
    connection.execute(
        """INSERT INTO media_assets
           (id,account_id,storage_key,original_filename,mime_type,byte_size,sha256,created_at)
           VALUES('media-1','customer-1','aa/object.bin','portrait.png','image/png',12,'digest','2026-01-01T00:00:00+00:00')"""
    )
    connection.execute(
        """INSERT INTO media_consent_events
           (id,account_id,media_id,consent_version,purpose,accepted_at)
           VALUES('consent-1','customer-1','media-1','v1','animation','2026-01-01T00:00:00+00:00')"""
    )
    connection.execute(
        """INSERT INTO media_deletion_queue(media_id,storage_key,requested_at)
           VALUES('media-1','aa/object.bin','2026-01-01T00:00:00+00:00')"""
    )
    connection.commit()
    assert connection.execute("SELECT COUNT(*) FROM media_assets").fetchone()[0] == 1
    connection.execute("DELETE FROM accounts WHERE id='customer-1'")
    connection.commit()
    assert connection.execute("SELECT COUNT(*) FROM media_assets").fetchone()[0] == 0
    assert connection.execute("SELECT COUNT(*) FROM media_consent_events").fetchone()[0] == 0
    connection.close()


def test_call_history_and_recording_consent_migrations_enforce_participants():
    connection = sqlite3.connect(":memory:")
    connection.execute("PRAGMA foreign_keys = ON")
    for migration in [
        "0001_initial.sql",
        "0004_call_invitations.sql",
        "0005_call_history_and_recording_consent.sql",
    ]:
        connection.executescript(Path("migrations", migration).read_text())

    for account_id, email in [
        ("caller-1", "caller@example.test"),
        ("callee-2", "callee@example.test"),
        ("outsider-3", "outsider@example.test"),
    ]:
        connection.execute(
            """INSERT INTO accounts
               (id,email,password_hash,password_salt,role,is_verified,is_active,created_at)
               VALUES(?,?, 'hash','salt','customer',1,1,'2026-01-01T00:00:00+00:00')""",
            (account_id, email),
        )
    connection.execute(
        """INSERT INTO call_invitations
           (id,caller_account_id,callee_account_id,status,created_at,expires_at,responded_at)
           VALUES('invite-1','caller-1','callee-2','accepted',
                  '2026-11-29T10:00:00+00:00','2026-11-29T10:01:00+00:00',
                  '2026-11-29T10:00:30+00:00')"""
    )
    connection.execute(
        """INSERT INTO call_rooms
           (id,invitation_id,caller_account_id,callee_account_id,status,created_at,expires_at)
           VALUES('room-1','invite-1','caller-1','callee-2','active',
                  '2026-11-29T10:00:30+00:00','2026-11-29T10:15:30+00:00')"""
    )
    connection.execute(
        """INSERT INTO call_recording_consents(room_id,account_id,consented,updated_at)
           VALUES('room-1','caller-1',1,'2026-11-29T10:01:00+00:00')"""
    )
    assert connection.execute(
        "SELECT started_at FROM call_rooms WHERE id='room-1'"
    ).fetchone()[0] is None
    # The Worker sets started_at only after both distinct participants authenticate.
    connection.execute(
        "UPDATE call_rooms SET started_at='2026-11-29T10:02:00+00:00' WHERE id='room-1'"
    )
    assert connection.execute(
        "SELECT started_at FROM call_rooms WHERE id='room-1'"
    ).fetchone()[0] == "2026-11-29T10:02:00+00:00"
    assert connection.execute(
        "SELECT COUNT(*) FROM call_recording_consents WHERE room_id='room-1' AND consented=1"
    ).fetchone()[0] == 1

    connection.execute(
        "UPDATE call_rooms SET status='ended',ended_at='2026-11-29T10:05:00+00:00' WHERE id='room-1'"
    )
    assert connection.execute(
        "SELECT ended_at FROM call_rooms WHERE id='room-1'"
    ).fetchone()[0] == "2026-11-29T10:05:00+00:00"

    with pytest.raises(sqlite3.IntegrityError, match="recording consent must belong to a call participant"):
        connection.execute(
            """INSERT INTO call_recording_consents(room_id,account_id,consented,updated_at)
               VALUES('room-1','outsider-3',1,'2026-11-29T10:01:00+00:00')"""
        )
    connection.close()


def test_admin_audit_migration_enforces_actor_foreign_key_and_indexes():
    connection = sqlite3.connect(':memory:')
    connection.execute('PRAGMA foreign_keys = ON')
    connection.executescript(Path('migrations/0001_initial.sql').read_text())
    connection.executescript(Path('migrations/0006_admin_audit_events.sql').read_text())
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert 'admin_audit_events' in tables
    connection.execute('''INSERT INTO accounts (id,email,password_hash,password_salt,role,is_verified,is_active,created_at) VALUES('admin-1','admin@example.test','hash','salt','admin',1,1,'2026-01-01T00:00:00Z')''')
    connection.execute('''INSERT INTO admin_audit_events (id,actor_account_id,action,target_type,target_id,details_json,created_at) VALUES('event-1','admin-1','customer_suspended','customer','customer-1','{}','2026-01-02T00:00:00Z')''')
    assert connection.execute("SELECT COUNT(*) FROM admin_audit_events WHERE actor_account_id='admin-1'").fetchone()[0] == 1
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute('''INSERT INTO admin_audit_events (id,actor_account_id,action,target_type,target_id,details_json,created_at) VALUES('event-2','missing-admin','invalid','customer','customer-2','{}','2026-01-02T00:00:00Z')''')
    indexes = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert 'idx_admin_audit_created' in indexes
    assert 'idx_admin_audit_target' in indexes
    connection.close()
