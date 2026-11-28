"""SQLite account and one-time email-verification token storage."""
import hashlib
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Optional

from .config import DATABASE_PATH, EMAIL_TOKEN_MINUTES, PASSWORD_ITERATIONS


def now() -> datetime:
    return datetime.now(timezone.utc)


def connect():
    db = sqlite3.connect(DATABASE_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init_db() -> None:
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS accounts (
            id TEXT PRIMARY KEY,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL,
            password_salt TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('customer','admin')),
            is_verified INTEGER NOT NULL DEFAULT 0,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS email_tokens (
            token_hash TEXT PRIMARY KEY,
            account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
            expires_at TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_email_tokens_account ON email_tokens(account_id);
        CREATE TABLE IF NOT EXISTS login_attempts (
            identity_hash TEXT PRIMARY KEY,
            failed_count INTEGER NOT NULL,
            window_started_at TEXT NOT NULL,
            blocked_until TEXT
        );
        CREATE TABLE IF NOT EXISTS revoked_tokens (
            jti TEXT PRIMARY KEY,
            expires_at TEXT NOT NULL,
            revoked_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS verification_resend_limits (
            account_id TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
            window_started_at TEXT NOT NULL,
            sent_count INTEGER NOT NULL,
            last_sent_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS media_assets (
            id TEXT PRIMARY KEY,
            account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
            storage_key TEXT NOT NULL UNIQUE,
            original_filename TEXT NOT NULL,
            mime_type TEXT NOT NULL,
            byte_size INTEGER NOT NULL,
            sha256 TEXT NOT NULL,
            created_at TEXT NOT NULL,
            deleted_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_media_assets_account ON media_assets(account_id, created_at);
        CREATE TABLE IF NOT EXISTS media_consent_events (
            id TEXT PRIMARY KEY,
            account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
            media_id TEXT NOT NULL REFERENCES media_assets(id) ON DELETE CASCADE,
            consent_version TEXT NOT NULL,
            purpose TEXT NOT NULL,
            accepted_at TEXT NOT NULL,
            revoked_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_media_consent_asset ON media_consent_events(media_id);
        CREATE TABLE IF NOT EXISTS media_deletion_queue (
            media_id TEXT PRIMARY KEY,
            storage_key TEXT NOT NULL,
            requested_at TEXT NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,
            completed_at TEXT,
            last_error TEXT
        );
        """)


def _password(password: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PASSWORD_ITERATIONS).hex()


def create_account(email: str, password: str, role: str = "customer") -> dict:
    import uuid
    salt = secrets.token_bytes(32)
    account_id = str(uuid.uuid4())
    created = now().isoformat()
    with connect() as db:
        db.execute(
            "INSERT INTO accounts(id,email,password_hash,password_salt,role,is_verified,is_active,created_at) VALUES(?,?,?,?,?,0,1,?)",
            (account_id, email.lower(), _password(password, salt), salt.hex(), role, created),
        )
    return {"id": account_id, "email": email.lower(), "role": role, "is_verified": False, "is_active": True}


def get_account_by_email(email: str) -> Optional[dict]:
    with connect() as db:
        row = db.execute("SELECT * FROM accounts WHERE email=? COLLATE NOCASE", (email,)).fetchone()
    return dict(row) if row else None


def get_account(account_id: str) -> Optional[dict]:
    with connect() as db:
        row = db.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
    return dict(row) if row else None


def verify_password(account: dict, password: str) -> bool:
    import hmac
    try:
        actual = bytes.fromhex(_password(password, bytes.fromhex(account["password_salt"])))
        expected = bytes.fromhex(account["password_hash"])
        return hmac.compare_digest(actual, expected)
    except (ValueError, KeyError):
        return False


def issue_email_token(account_id: str) -> str:
    raw = secrets.token_urlsafe(32)
    digest = hashlib.sha256(raw.encode()).hexdigest()
    created = now()
    expiry = created + timedelta(minutes=EMAIL_TOKEN_MINUTES)
    with connect() as db:
        db.execute("DELETE FROM email_tokens WHERE account_id=?", (account_id,))
        db.execute("INSERT INTO email_tokens(token_hash,account_id,expires_at,created_at) VALUES(?,?,?,?)",
                   (digest, account_id, expiry.isoformat(), created.isoformat()))
    return raw


def consume_email_token(raw: str) -> bool:
    digest = hashlib.sha256(raw.encode()).hexdigest()
    with connect() as db:
        row = db.execute("SELECT account_id,expires_at FROM email_tokens WHERE token_hash=?", (digest,)).fetchone()
        if not row:
            return False
        db.execute("DELETE FROM email_tokens WHERE token_hash=?", (digest,))
        if datetime.fromisoformat(row["expires_at"]) <= now():
            return False
        db.execute("UPDATE accounts SET is_verified=1 WHERE id=?", (row["account_id"],))
        return True


def create_trusted_admin(email: str, password: str) -> dict:
    """Provisioned only by an operator-controlled local command, never an HTTP route."""
    return create_account(email, password, role="admin")

def _login_identity(email: str, ip_address: str) -> str:
    return hashlib.sha256((email.lower() + "|" + ip_address).encode()).hexdigest()


def login_is_blocked(email: str, ip_address: str) -> bool:
    identity = _login_identity(email, ip_address)
    with connect() as db:
        row = db.execute("SELECT blocked_until FROM login_attempts WHERE identity_hash=?", (identity,)).fetchone()
    return bool(row and row["blocked_until"] and datetime.fromisoformat(row["blocked_until"]) > now())


def record_login_failure(email: str, ip_address: str) -> None:
    identity = _login_identity(email, ip_address)
    current = now()
    with connect() as db:
        row = db.execute("SELECT failed_count,window_started_at,blocked_until FROM login_attempts WHERE identity_hash=?", (identity,)).fetchone()
        if not row or datetime.fromisoformat(row["window_started_at"]) < current - timedelta(minutes=15):
            db.execute(
                "INSERT OR REPLACE INTO login_attempts(identity_hash,failed_count,window_started_at,blocked_until) VALUES(?,1,?,NULL)",
                (identity, current.isoformat()),
            )
            return
        if row["blocked_until"] and datetime.fromisoformat(row["blocked_until"]) > current:
            return
        count = int(row["failed_count"]) + 1
        blocked_until = (current + timedelta(minutes=15)).isoformat() if count >= 5 else None
        db.execute(
            "UPDATE login_attempts SET failed_count=?,blocked_until=? WHERE identity_hash=?",
            (count, blocked_until, identity),
        )


def clear_login_failures(email: str, ip_address: str) -> None:
    identity = _login_identity(email, ip_address)
    with connect() as db:
        db.execute("DELETE FROM login_attempts WHERE identity_hash=?", (identity,))

def revoke_token(jti: str, expires_at: int) -> None:
    with connect() as db:
        db.execute(
            "INSERT OR REPLACE INTO revoked_tokens(jti,expires_at,revoked_at) VALUES(?,?,?)",
            (jti, datetime.fromtimestamp(expires_at, timezone.utc).isoformat(), now().isoformat()),
        )


def token_is_revoked(jti: str) -> bool:
    with connect() as db:
        row = db.execute("SELECT 1 FROM revoked_tokens WHERE jti=?", (jti,)).fetchone()
    return row is not None


def cleanup_expired_revocations() -> int:
    with connect() as db:
        cursor = db.execute("DELETE FROM revoked_tokens WHERE expires_at<=?", (now().isoformat(),))
        return cursor.rowcount


def allow_verification_resend(account_id: str) -> bool:
    current = now()
    with connect() as db:
        row = db.execute(
            "SELECT window_started_at,sent_count,last_sent_at FROM verification_resend_limits WHERE account_id=?",
            (account_id,),
        ).fetchone()
        if not row or datetime.fromisoformat(row["window_started_at"]) <= current - timedelta(hours=1):
            db.execute(
                """INSERT OR REPLACE INTO verification_resend_limits
                (account_id,window_started_at,sent_count,last_sent_at) VALUES(?,?,1,?)""",
                (account_id, current.isoformat(), current.isoformat()),
            )
            return True
        if int(row["sent_count"]) >= 3:
            return False
        if datetime.fromisoformat(row["last_sent_at"]) > current - timedelta(seconds=60):
            return False
        db.execute(
            "UPDATE verification_resend_limits SET sent_count=sent_count+1,last_sent_at=? WHERE account_id=?",
            (current.isoformat(), account_id),
        )
        return True
