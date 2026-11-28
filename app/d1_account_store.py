"""D1-backed account repository for Cloudflare Workers.

This mirrors the SQLite staging repository without changing local development.
Pass the request's DB binding to each instance; never cache it globally.
"""
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from .cloudflare_d1 import D1Store
from .worker_crypto import constant_time_equal, pbkdf2_sha256, sha256_hex


def _now():
    return datetime.now(timezone.utc)

async def _login_identity(email: str, ip_address: str) -> str:
    return await sha256_hex((email.lower() + "|" + ip_address).encode())


class D1AccountStore:
    def __init__(self, binding):
        self.db = D1Store(binding)

    async def clear_email_tokens(self, account_id: str) -> None:
        await self.db.run("DELETE FROM email_tokens WHERE account_id=?", (account_id,))

    async def delete_unverified_account(self, account_id: str) -> bool:
        result = await self.db.run(
            "DELETE FROM accounts WHERE id=? AND is_verified=0",
            (account_id,),
        )
        return result["changes"] > 0

    async def get_by_email(self, email: str):
        return await self.db.first("SELECT * FROM accounts WHERE email=? COLLATE NOCASE", (email,))

    async def get(self, account_id: str):
        return await self.db.first("SELECT * FROM accounts WHERE id=?", (account_id,))

    async def create(self, email: str, password: str, role: str = "customer"):
        salt = secrets.token_bytes(32)
        account_id = str(uuid.uuid4())
        created = _now().isoformat()
        await self.db.run(
            """INSERT INTO accounts
            (id,email,password_hash,password_salt,role,is_verified,is_active,created_at)
            VALUES(?,?,?,?,?,0,1,?)""",
            (account_id, email.lower(), await pbkdf2_sha256(password, salt),
             salt.hex(), role, created),
        )
        return {
            "id": account_id, "email": email.lower(), "role": role,
            "is_verified": 0, "is_active": 1, "created_at": created,
        }

    async def verify_password(self, account: dict, password: str) -> bool:
        try:
            salt = bytes.fromhex(account["password_salt"])
            actual = bytes.fromhex(await pbkdf2_sha256(password, salt))
            expected = bytes.fromhex(account["password_hash"])
            return constant_time_equal(actual, expected)
        except (ValueError, KeyError, TypeError):
            return False

    async def issue_email_token(self, account_id: str) -> str:
        raw = secrets.token_urlsafe(32)
        digest = await sha256_hex(raw.encode())
        created = _now()
        expiry = created + timedelta(minutes=30)
        await self.db.batch([
            ("DELETE FROM email_tokens WHERE account_id=?", (account_id,)),
            ("""INSERT INTO email_tokens(token_hash,account_id,expires_at,created_at)
                VALUES(?,?,?,?)""",
             (digest, account_id, expiry.isoformat(), created.isoformat())),
        ])
        return raw

    async def consume_email_token(self, raw: str) -> bool:
        digest = await sha256_hex(raw.encode())
        current = _now().isoformat()
        # Verify and consume in one D1 batch. The conditional subquery means
        # concurrent requests cannot both redeem the same one-time token.
        results = await self.db.batch([
            ("""UPDATE accounts SET is_verified=1
                WHERE id=(SELECT account_id FROM email_tokens
                          WHERE token_hash=? AND expires_at>?)""",
             (digest, current)),
            ("DELETE FROM email_tokens WHERE token_hash=?", (digest,)),
        ])
        return bool(results and results[0]["changes"] > 0)

    async def login_is_blocked(self, email: str, ip_address: str) -> bool:
        identity = await _login_identity(email, ip_address)
        row = await self.db.first(
            "SELECT blocked_until FROM login_attempts WHERE identity_hash=?", (identity,)
        )
        return bool(row and row["blocked_until"] and
                    datetime.fromisoformat(row["blocked_until"]) > _now())

    async def record_login_failure(self, email: str, ip_address: str) -> None:
        identity = await _login_identity(email, ip_address)
        current = _now()
        now_text = current.isoformat()
        window_cutoff = (current - timedelta(minutes=15)).isoformat()
        next_block = (current + timedelta(minutes=15)).isoformat()
        # Atomic update prevents parallel bad-password attempts from being lost.
        # An expired block starts a fresh window instead of locking forever.
        await self.db.run(
            """INSERT INTO login_attempts
               (identity_hash,failed_count,window_started_at,blocked_until)
               VALUES(?,1,?,NULL)
               ON CONFLICT(identity_hash) DO UPDATE SET
                 failed_count=CASE
                   WHEN login_attempts.window_started_at<=?
                     OR (login_attempts.blocked_until IS NOT NULL
                         AND login_attempts.blocked_until<=?) THEN 1
                   ELSE login_attempts.failed_count+1 END,
                 window_started_at=CASE
                   WHEN login_attempts.window_started_at<=?
                     OR (login_attempts.blocked_until IS NOT NULL
                         AND login_attempts.blocked_until<=?) THEN excluded.window_started_at
                   ELSE login_attempts.window_started_at END,
                 blocked_until=CASE
                   WHEN login_attempts.window_started_at<=?
                     OR (login_attempts.blocked_until IS NOT NULL
                         AND login_attempts.blocked_until<=?) THEN NULL
                   WHEN login_attempts.failed_count+1>=5 THEN ?
                   ELSE login_attempts.blocked_until END
               WHERE login_attempts.window_started_at<=?
                  OR login_attempts.blocked_until IS NULL
                  OR login_attempts.blocked_until<=?""",
            (identity, now_text, window_cutoff, now_text,
             window_cutoff, now_text, window_cutoff, now_text,
             window_cutoff, now_text, next_block, window_cutoff, now_text),
        )

    async def clear_login_failures(self, email: str, ip_address: str) -> None:
        identity = _login_identity(email, ip_address)
        await self.db.run("DELETE FROM login_attempts WHERE identity_hash=?", (identity,))

    async def allow_verification_resend(self, account_id: str) -> bool:
        current = _now()
        now_text = current.isoformat()
        cutoff = (current - timedelta(seconds=60)).isoformat()
        hour_ago = (current - timedelta(hours=1)).isoformat()
        # A single conditional UPSERT prevents concurrent requests from
        # bypassing the one-minute cooldown or three-per-hour cap.
        result = await self.db.run(
            """INSERT INTO verification_resend_limits
               (account_id,window_started_at,sent_count,last_sent_at)
               VALUES(?,?,1,?)
               ON CONFLICT(account_id) DO UPDATE SET
                 window_started_at=CASE
                   WHEN verification_resend_limits.window_started_at<=? THEN excluded.window_started_at
                   ELSE verification_resend_limits.window_started_at END,
                 sent_count=CASE
                   WHEN verification_resend_limits.window_started_at<=? THEN 1
                   ELSE verification_resend_limits.sent_count+1 END,
                 last_sent_at=excluded.last_sent_at
               WHERE verification_resend_limits.window_started_at<=?
                  OR (verification_resend_limits.sent_count<3
                      AND verification_resend_limits.last_sent_at<=?)""",
            (account_id, now_text, now_text, hour_ago, hour_ago, hour_ago, cutoff),
        )
        return result["changes"] > 0

    async def revoke_token(self, jti: str, expires_at: int) -> None:
        await self.db.run(
            """INSERT OR REPLACE INTO revoked_tokens(jti,expires_at,revoked_at)
               VALUES(?,?,?)""",
            (jti, datetime.fromtimestamp(expires_at, timezone.utc).isoformat(), _now().isoformat()),
        )

    async def token_is_revoked(self, jti: str) -> bool:
        return bool(await self.db.first("SELECT 1 AS found FROM revoked_tokens WHERE jti=?", (jti,)))
