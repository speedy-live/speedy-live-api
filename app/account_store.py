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
