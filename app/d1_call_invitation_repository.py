"""Durable, account-scoped call invitation records stored in D1."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from .cloudflare_d1 import D1Store

INVITATION_TTL_SECONDS = 60
VALID_RESPONSES = {"accepted", "rejected"}


def _now():
    return datetime.now(timezone.utc)


def _iso(value):
    return value.isoformat()


class D1CallInvitationRepository:
    def __init__(self, binding):
        self.db = D1Store(binding)

    async def create(self, caller_id: str, callee_id: str) -> dict:
        if not caller_id or not callee_id or caller_id == callee_id:
            raise ValueError("A different customer account is required.")
        now = _now()
        created_at = _iso(now)
        expires_at = _iso(now + timedelta(seconds=INVITATION_TTL_SECONDS))
        invitation_id = str(uuid.uuid4())
        # Release the unique pending-pair slot for invitations that have timed out.
        await self.db.run(
            "UPDATE call_invitations SET status='expired' WHERE status='pending' AND expires_at<=?",
            (created_at,),
        )
        result = await self.db.run(
            """INSERT INTO call_invitations
               (id,caller_account_id,callee_account_id,status,created_at,expires_at)
               SELECT ?,?,?, 'pending',?,?
               WHERE NOT EXISTS (
                 SELECT 1 FROM call_invitations
                 WHERE status='pending' AND expires_at>?
                   AND (
                     (caller_account_id=? AND callee_account_id=?)
                     OR (caller_account_id=? AND callee_account_id=?)
                   )
               )""",
            (invitation_id, caller_id, callee_id, created_at, expires_at,
             created_at, caller_id, callee_id, callee_id, caller_id),
        )
        if result["changes"] != 1:
            raise ValueError("There is already a pending call invitation between these customers.")
        return {
            "id": invitation_id,
            "caller_account_id": caller_id,
            "callee_account_id": callee_id,
            "status": "pending",
            "created_at": created_at,
            "expires_at": expires_at,
        }

    async def accept(self, account_id: str, invitation_id: str) -> dict:
        """Atomically accept an invitation and create its durable room record."""
        now = _now()
        created_at = _iso(now)
        expires_at = _iso(now + timedelta(minutes=15))
        room_id = uuid.uuid4().hex
        results = await self.db.batch([
            ("""UPDATE call_invitations
                SET status='accepted',responded_at=?
                WHERE id=? AND callee_account_id=? AND status='pending' AND expires_at>?""",
             (created_at, invitation_id, account_id, created_at)),
            ("""INSERT INTO call_rooms
                (id,invitation_id,caller_account_id,callee_account_id,status,created_at,expires_at,started_at)
                SELECT ?,id,caller_account_id,callee_account_id,'active',?,?,?
                FROM call_invitations
                WHERE id=? AND callee_account_id=? AND status='accepted' AND responded_at=?""",
             (room_id, created_at, expires_at, created_at, invitation_id, account_id, created_at)),
        ])
        if not results or results[0]["changes"] != 1 or results[1]["changes"] != 1:
            raise ValueError("Pending call invitation not found or already answered.")
        room = await self.db.first(
            """SELECT id,invitation_id,caller_account_id,callee_account_id,status,created_at,expires_at
               FROM call_rooms WHERE id=? AND callee_account_id=?""",
            (room_id, account_id),
        )
        if not room:
            raise RuntimeError("Accepted call room could not be loaded.")
        return room

    async def list_for_account(self, account_id: str, limit: int = 50) -> list[dict]:
        now = _iso(_now())
        await self.db.run(
            """UPDATE call_invitations SET status='expired'
               WHERE status='pending' AND expires_at<=?
                 AND (caller_account_id=? OR callee_account_id=?)""",
            (now, account_id, account_id),
        )
        return await self.db.all(
            """SELECT i.id,i.caller_account_id,i.callee_account_id,i.status,
                      i.created_at,i.expires_at,i.responded_at,r.id AS room_id,
                      r.expires_at AS room_expires_at,r.status AS room_status
               FROM call_invitations i
               LEFT JOIN call_rooms r ON r.invitation_id=i.id
               WHERE i.caller_account_id=? OR i.callee_account_id=?
               ORDER BY i.created_at DESC LIMIT ?""",
            (account_id, account_id, max(1, min(int(limit), 100))),
        )

    async def respond(self, account_id: str, invitation_id: str, response: str) -> bool:
        if response not in {"rejected"}:
            raise ValueError("Use accept() to accept and create the call room.")
        now = _iso(_now())
        result = await self.db.run(
            """UPDATE call_invitations
               SET status=?,responded_at=?
               WHERE id=? AND callee_account_id=? AND status='pending' AND expires_at>?""",
            (response, now, invitation_id, account_id, now),
        )
        return result["changes"] == 1

    async def cancel(self, account_id: str, invitation_id: str) -> bool:
        now = _iso(_now())
        result = await self.db.run(
            """UPDATE call_invitations
               SET status='cancelled',responded_at=?
               WHERE id=? AND caller_account_id=? AND status='pending' AND expires_at>?""",
            (now, invitation_id, account_id, now),
        )
        return result["changes"] == 1
