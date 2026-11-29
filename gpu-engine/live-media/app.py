"""SPEEDY LIVE owned signaling service prototype.

This service exchanges WebRTC signaling messages only; it does not transport media.
Room state is process-local and this service is not production-ready for multi-replica use.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

ROOM_ID_RE = re.compile(r"^[a-f0-9]{32}$")
ACCOUNT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
MAX_FRAME_BYTES = 64 * 1024
MAX_MESSAGES_PER_MINUTE = 120
AUTH_TIMEOUT_SECONDS = 5
DEFAULT_MAX_ACTIVE_ROOMS = 5000
ALLOWED_SIGNAL_TYPES = {"offer", "answer", "ice", "hangup"}


def _secret(name: str, minimum: int = 32) -> bytes:
    value = os.getenv(name, "")
    if len(value.encode("utf-8")) < minimum:
        raise RuntimeError(f"{name} must be configured with at least {minimum} bytes.")
    return value.encode("utf-8")


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _sign(payload: dict[str, Any], secret: bytes) -> str:
    body = _b64(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    signature = _b64(hmac.new(secret, body.encode(), hashlib.sha256).digest())
    return body + "." + signature


def _verify(token: str, secret: bytes) -> dict[str, Any]:
    try:
        if not isinstance(token, str) or len(token) > 2048:
            raise ValueError("malformed")
        body, supplied = token.split(".", 1)
        expected = _b64(hmac.new(secret, body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(supplied, expected):
            raise ValueError("bad signature")
        payload = json.loads(_unb64(body))
        if not isinstance(payload, dict) or set(payload) != {"sub", "room", "exp", "nonce"}:
            raise ValueError("malformed claims")
        expiry = payload["exp"]
        if not isinstance(expiry, int) or isinstance(expiry, bool) or expiry <= int(time.time()):
            raise ValueError("expired or malformed")
        if not isinstance(payload["nonce"], str) or not 16 <= len(payload["nonce"]) <= 128:
            raise ValueError("missing nonce")
        if not isinstance(payload["sub"], str) or not ACCOUNT_ID_RE.fullmatch(payload["sub"]):
            raise ValueError("invalid subject")
        if not isinstance(payload["room"], str) or not ROOM_ID_RE.fullmatch(payload["room"]):
            raise ValueError("invalid room")
        return payload
    except Exception as exc:
        raise ValueError("Invalid or expired participant ticket.") from exc


@dataclass
class Room:
    room_id: str
    participants: set[str]
    expires_at: int
    sockets: dict[str, WebSocket] = field(default_factory=dict)
    consumed_ticket_nonces: set[str] = field(default_factory=set)


class CreateRoomRequest(BaseModel):
    participants: list[str] = Field(min_length=2, max_length=2)


app = FastAPI(title="SPEEDY LIVE Signaling", version="0.2.0")
origins = [item.strip() for item in os.getenv("SPEEDY_LIVE_ALLOWED_ORIGINS", "").split(",") if item.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)

_rooms: dict[str, Room] = {}


def _configured() -> tuple[bytes, bytes]:
    return _secret("SPEEDY_LIVE_INTERNAL_TOKEN"), _secret("SPEEDY_LIVE_TICKET_SECRET")


def _purge_expired_rooms(now: int) -> int:
    """Remove expired room records so abandoned sessions cannot grow memory forever."""
    expired = [
        room_id for room_id, room in _rooms.items()
        if room.expires_at <= now
    ]
    for room_id in expired:
        _rooms.pop(room_id, None)
    return len(expired)


def _max_active_rooms() -> int:
    raw = os.getenv("SPEEDY_LIVE_MAX_ACTIVE_ROOMS", str(DEFAULT_MAX_ACTIVE_ROOMS))
    try:
        value = int(raw)
    except ValueError as exc:
        raise HTTPException(status_code=500, detail="Room capacity configuration is invalid.") from exc
    if not 1 <= value <= 50000:
        raise HTTPException(status_code=500, detail="Room capacity configuration is invalid.")
    return value


@app.get("/health")
async def health():
    return {"status": "ok", "service": "speedy-live-signaling", "media_transport": False}


@app.get("/ready")
async def readiness():
    # Liveness is not production readiness: state is currently process-local.
    return {
        "ready": False,
        "service": "speedy-live-signaling",
        "room_state": "process_local",
        "distributed_presence": False,
        "media_transport": False,
        "turn_configured": False,
        "recording": False,
        "reason": "Durable room state, distributed presence, TURN and media transport are not implemented.",
    }


@app.post("/internal/rooms")
async def create_room(request: CreateRoomRequest, authorization: str | None = Header(default=None)):
    try:
        internal_secret, ticket_secret = _configured()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Signaling service is not configured.") from exc
    expected = "Bearer " + internal_secret.decode("utf-8")
    if not authorization or not hmac.compare_digest(authorization, expected):
        raise HTTPException(status_code=401, detail="Unauthorized")
    if len(set(request.participants)) != 2 or any(not ACCOUNT_ID_RE.fullmatch(p) for p in request.participants):
        raise HTTPException(status_code=422, detail="Exactly two distinct valid participant IDs are required.")

    now = int(time.time())
    _purge_expired_rooms(now)
    if len(_rooms) >= _max_active_rooms():
        raise HTTPException(status_code=503, detail="Signaling room capacity is temporarily full.")

    try:
        ttl = int(os.getenv("SPEEDY_LIVE_ROOM_TTL_SECONDS", "900"))
    except ValueError as exc:
        raise HTTPException(status_code=500, detail="Room TTL configuration is invalid.") from exc
    if not 60 <= ttl <= 3600:
        raise HTTPException(status_code=500, detail="Room TTL configuration is invalid.")

    room_id = secrets.token_hex(16)
    room = Room(room_id, set(request.participants), now + ttl)
    _rooms[room_id] = room
    tickets = {}
    for account_id in request.participants:
        tickets[account_id] = _sign({
            "sub": account_id,
            "room": room_id,
            "exp": room.expires_at,
            "nonce": secrets.token_urlsafe(18),
        }, ticket_secret)
    return {"room_id": room_id, "expires_at": room.expires_at, "participant_tickets": tickets}


@app.websocket("/v1/rooms/{room_id}/signal")
async def signal(websocket: WebSocket, room_id: str):
    if not ROOM_ID_RE.fullmatch(room_id):
        await websocket.close(code=1008)
        return
    try:
        _, ticket_secret = _configured()
    except RuntimeError:
        await websocket.close(code=1011)
        return
    room = _rooms.get(room_id)
    if room is None or room.expires_at <= int(time.time()):
        _rooms.pop(room_id, None)
        await websocket.close(code=1008)
        return

    await websocket.accept()
    account_id = None
    try:
        try:
            auth_frame = await asyncio.wait_for(
                websocket.receive_text(), timeout=AUTH_TIMEOUT_SECONDS
            )
        except asyncio.TimeoutError:
            await websocket.close(code=1008)
            return
        if len(auth_frame.encode("utf-8")) > 4096:
            await websocket.close(code=1009)
            return
        auth_data = json.loads(auth_frame)
        if not isinstance(auth_data, dict) or set(auth_data) != {"type", "ticket"} or auth_data["type"] != "auth":
            await websocket.close(code=1008)
            return
        if not isinstance(auth_data["ticket"], str):
            await websocket.close(code=1008)
            return
        claims = _verify(auth_data["ticket"], ticket_secret)
        account_id = claims["sub"]
        nonce = claims["nonce"]
        if claims["room"] != room_id or account_id not in room.participants:
            await websocket.close(code=1008)
            return
        if room.expires_at <= int(time.time()):
            await websocket.close(code=1008)
            return
        if nonce in room.consumed_ticket_nonces or account_id in room.sockets:
            await websocket.close(code=1008)
            return
        room.consumed_ticket_nonces.add(nonce)
        room.sockets[account_id] = websocket
        await websocket.send_json({"type": "ready", "room_id": room_id})

        message_times: list[float] = []
        while True:
            if room.expires_at <= int(time.time()):
                await websocket.close(code=1008)
                break
            raw = await websocket.receive_text()
            if len(raw.encode("utf-8")) > MAX_FRAME_BYTES:
                await websocket.close(code=1009)
                break
            now = time.monotonic()
            message_times = [stamp for stamp in message_times if now - stamp < 60]
            if len(message_times) >= MAX_MESSAGES_PER_MINUTE:
                await websocket.close(code=1013)
                break
            message_times.append(now)
            try:
                message = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.close(code=1007)
                break
            if not isinstance(message, dict) or set(message) != {"type", "to", "payload"}:
                await websocket.close(code=1008)
                break
            kind, recipient, payload = message["type"], message["to"], message["payload"]
            if not isinstance(kind, str) or not isinstance(recipient, str):
                await websocket.close(code=1008)
                break
            if kind not in ALLOWED_SIGNAL_TYPES or recipient not in room.participants or recipient == account_id:
                await websocket.close(code=1008)
                break
            if not isinstance(payload, dict) or len(json.dumps(payload).encode("utf-8")) > MAX_FRAME_BYTES - 512:
                await websocket.close(code=1009)
                break
            target = room.sockets.get(recipient)
            if target is not None:
                try:
                    await target.send_json({"type": kind, "from": account_id, "payload": payload})
                except (RuntimeError, WebSocketDisconnect):
                    room.sockets.pop(recipient, None)
            if kind == "hangup":
                break
    except WebSocketDisconnect:
        pass
    except (ValueError, KeyError, json.JSONDecodeError):
        try:
            await websocket.close(code=1008)
        except RuntimeError:
            pass
    finally:
        if account_id is not None and room.sockets.get(account_id) is websocket:
            room.sockets.pop(account_id, None)
