import sqlite3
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
