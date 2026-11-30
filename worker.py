"""Cloudflare Python Worker entrypoint for the D1/KV-backed API and call rooms."""
import base64
import json
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from js import WebSocketPair
from workers import DurableObject, Response, WorkerEntrypoint, asgi

from app.cloudflare_app import app
from app.cloudflare_d1 import D1Store
from app.d1_media_repository import D1MediaRepository
from app.d1_processing_job_repository import D1ProcessingJobRepository
from app.media_deletion_consumer import process_deletion_message
from app.processing_consumer import process_processing_message
from app.worker_crypto import constant_time_equal, hmac_sha256

PROCESSING_QUEUE = "speedy-live-processing-jobs-staging"
DELETION_QUEUE = "speedy-live-media-deletions-staging"
ROOM_ID_RE = re.compile(r"^[a-f0-9]{32}$")
MAX_SIGNAL_FRAME_BYTES = 64 * 1024
MAX_SIGNAL_MESSAGES_PER_MINUTE = 120
MAX_PENDING_SIGNAL_MESSAGES = 32
MAX_PENDING_SIGNAL_BYTES = 256 * 1024
ALLOWED_SIGNAL_TYPES = {"offer", "answer", "ice", "hangup"}


def _b64decode(value):
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


async def _call_ticket_key(env):
    secret = getattr(env, "JWT_SECRET", None)
    if not secret or len(str(secret)) < 32:
        return None
    # Domain separation keeps call tickets cryptographically distinct from API JWTs.
    return await hmac_sha256(str(secret).encode(), b"speedy-live-call-ticket-v1")


async def _verify_call_ticket(token, env):
    try:
        if not isinstance(token, str) or len(token) > 2048:
            raise ValueError("ticket size")
        body, supplied_signature = token.split(".", 1)
        key = await _call_ticket_key(env)
        if key is None:
            raise ValueError("ticket key unavailable")
        expected = await hmac_sha256(key, body.encode())
        supplied = _b64decode(supplied_signature)
        if not constant_time_equal(expected, supplied):
            raise ValueError("ticket signature")
        claims = json.loads(_b64decode(body))
        if not isinstance(claims, dict) or set(claims) != {"sub", "room", "exp", "nonce"}:
            raise ValueError("ticket claims")
        if not isinstance(claims["sub"], str) or not claims["sub"]:
            raise ValueError("ticket subject")
        if not isinstance(claims["room"], str) or not ROOM_ID_RE.fullmatch(claims["room"]):
            raise ValueError("ticket room")
        if not isinstance(claims["exp"], int) or isinstance(claims["exp"], bool) or claims["exp"] <= int(time.time()):
            raise ValueError("ticket expiry")
        if not isinstance(claims["nonce"], str) or not 16 <= len(claims["nonce"]) <= 128:
            raise ValueError("ticket nonce")
        return claims
    except Exception:
        return None


class CallRoomDurableObject(DurableObject):
    """One durable coordinator per accepted call room; hibernatable WebSockets."""

    def __init__(self, ctx, env):
        super().__init__(ctx, env)
        self.ctx = ctx
        self.env = env

    async def fetch(self, request):
        if request.method != "GET" or request.headers.get("Upgrade", "").lower() != "websocket":
            return Response("WebSocket upgrade required", status=426)

        parsed = urlparse(request.url)
        match = re.fullmatch(r"/calls/rooms/([a-f0-9]{32})/signal", parsed.path)
        if not match:
            return Response("Invalid call room", status=404)
        room_id = match.group(1)
        origin = request.headers.get("Origin")
        allowed_origins = {
            value.strip()
            for value in str(getattr(self.env, "ALLOWED_ORIGINS", "")).split(",")
            if value.strip()
        }
        if not origin or origin not in allowed_origins:
            return Response("Origin not allowed", status=403)

        now = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + "+00:00"
        room = await D1Store(self.env.DB).first(
            """SELECT id,caller_account_id,callee_account_id,expires_at
               FROM call_rooms
               WHERE id=? AND status='active' AND expires_at>?""",
            (room_id, now),
        )
        if not room:
            return Response("Active call room not found", status=404)

        if len(self.ctx.get_websockets()) >= 2:
            return Response("Call room is full", status=429)

        await self.ctx.storage.put("room_id", room_id)
        await self.ctx.storage.put("room:" + room_id, {
            "caller_account_id": room["caller_account_id"],
            "callee_account_id": room["callee_account_id"],
            "expires_at": room["expires_at"],
        })

        client, server = WebSocketPair.new().object_values()
        self.ctx.acceptWebSocket(server)
        await self.ctx.storage.setAlarm(int(time.time() * 1000) + 5000)
        server.serializeAttachment({
            "room_id": room_id,
            "authenticated": False,
            "message_times": [],
        })
        server.send(json.dumps({"type": "auth_required"}))
        return Response(None, status=101, web_socket=client)

    async def webSocketMessage(self, websocket, message):
        attachment = websocket.deserializeAttachment() or {}
        room_id = attachment.get("room_id")
        if not room_id or not isinstance(message, str):
            websocket.close(1008, "Invalid signaling connection")
            return
        if len(message.encode("utf-8")) > MAX_SIGNAL_FRAME_BYTES:
            websocket.close(1009, "Message too large")
            return

        room = await self.ctx.storage.get("room:" + room_id)
        if not room:
            websocket.close(1008, "Call room unavailable")
            return

        if attachment.get("authenticated") is not True:
            try:
                room_expiry = int(__import__("datetime").datetime.fromisoformat(
                    room["expires_at"].replace("Z", "+00:00")
                ).timestamp())
            except Exception:
                websocket.close(1011, "Invalid room expiry")
                return
            if room_expiry <= int(time.time()):
                websocket.close(1008, "Call room expired")
                return
            try:
                auth_data = json.loads(message)
            except ValueError:
                websocket.close(1008, "Authentication required")
                return
            if (not isinstance(auth_data, dict) or set(auth_data) != {"type", "ticket"}
                    or auth_data.get("type") != "auth"):
                websocket.close(1008, "Authentication required")
                return
            claims = await _verify_call_ticket(auth_data.get("ticket"), self.env)
            participants = {room["caller_account_id"], room["callee_account_id"]}
            if not claims or claims["room"] != room_id or claims["sub"] not in participants:
                websocket.close(1008, "Invalid or expired call ticket")
                return
            nonce_key = "used-ticket:" + claims["nonce"]
            if await self.ctx.storage.get(nonce_key):
                websocket.close(1008, "Call ticket already used")
                return
            for existing in self.ctx.get_websockets():
                if existing is websocket:
                    continue
                existing_state = existing.deserializeAttachment() or {}
                if existing_state.get("authenticated") is True and existing_state.get("account_id") == claims["sub"]:
                    websocket.close(1008, "Participant already connected")
                    return
            await self.ctx.storage.put(nonce_key, True)
            attachment["account_id"] = claims["sub"]
            attachment["authenticated"] = True
            attachment["message_times"] = []
            websocket.serializeAttachment(attachment)
            websocket.send(json.dumps({"type": "ready", "room_id": room_id}))
            pending_key = "pending:" + room_id + ":" + claims["sub"]
            pending_messages = await self.ctx.storage.get(pending_key) or []
            if pending_messages:
                await self.ctx.storage.delete(pending_key)
                for pending_message in pending_messages:
                    websocket.send(json.dumps(pending_message))
            sockets = self.ctx.get_websockets()
            authenticated_accounts = {
                (socket.deserializeAttachment() or {}).get("account_id")
                for socket in sockets
                if (socket.deserializeAttachment() or {}).get("authenticated") is True
            }
            if len(sockets) == 2 and authenticated_accounts == participants:
                room_expiry_ms = int(room_expiry * 1000)
                await self.ctx.storage.setAlarm(room_expiry_ms)
                # Record the actual media-session start only after both distinct
                # participants have authenticated to the same accepted room.
                await D1Store(self.env.DB).run(
                    "UPDATE call_rooms SET started_at=COALESCE(started_at,?) WHERE id=? AND status='active'",
                    (datetime.now(timezone.utc).isoformat(), room_id),
                )
            return

        account_id = attachment.get("account_id")
        if not account_id:
            websocket.close(1008, "Invalid signaling connection")
            return
        now = int(time.time())
        try:
            expiry = int(__import__("datetime").datetime.fromisoformat(
                room["expires_at"].replace("Z", "+00:00")
            ).timestamp())
        except Exception:
            websocket.close(1011, "Invalid room expiry")
            return
        if expiry <= now:
            websocket.close(1008, "Call room expired")
            return

        times = [stamp for stamp in attachment.get("message_times", []) if now - stamp < 60]
        if len(times) >= MAX_SIGNAL_MESSAGES_PER_MINUTE:
            websocket.close(1013, "Signaling rate limit exceeded")
            return
        times.append(now)
        attachment["message_times"] = times
        websocket.serializeAttachment(attachment)

        try:
            data = json.loads(message)
        except ValueError:
            websocket.close(1007, "Invalid JSON")
            return
        if not isinstance(data, dict) or set(data) != {"type", "to", "payload"}:
            websocket.close(1008, "Invalid signaling message")
            return
        kind, recipient, payload = data["type"], data["to"], data["payload"]
        if not isinstance(kind, str) or not isinstance(recipient, str):
            websocket.close(1008, "Invalid signaling message")
            return
        if kind not in ALLOWED_SIGNAL_TYPES or not isinstance(payload, dict):
            websocket.close(1008, "Unsupported signaling message")
            return
        participants = {room["caller_account_id"], room["callee_account_id"]}
        if account_id not in participants or recipient not in participants or recipient == account_id:
            websocket.close(1008, "Invalid room participant")
            return
        if len(json.dumps(payload).encode("utf-8")) > MAX_SIGNAL_FRAME_BYTES - 512:
            websocket.close(1009, "Signaling payload too large")
            return

        outgoing = {"type": kind, "from": account_id, "payload": payload}
        peer_socket = None
        for peer in self.ctx.get_websockets():
            peer_state = peer.deserializeAttachment() or {}
            if (peer_state.get("authenticated") is True
                    and peer_state.get("account_id") == recipient
                    and peer_state.get("room_id") == room_id):
                peer_socket = peer
                break

        if peer_socket is not None:
            try:
                peer_socket.send(json.dumps(outgoing))
                if kind == "hangup":
                    peer_socket.close(1000, "Call ended")
            except Exception:
                pass
        elif kind != "hangup":
            # The first participant may join before the second. Persist bounded
            # offer/answer/ICE messages so the initial SDP offer is not lost.
            pending_key = "pending:" + room_id + ":" + recipient
            pending = await self.ctx.storage.get(pending_key) or []
            encoded = json.dumps(outgoing)
            pending_size = sum(len(json.dumps(item).encode("utf-8")) for item in pending)
            if (len(pending) >= MAX_PENDING_SIGNAL_MESSAGES
                    or pending_size + len(encoded.encode("utf-8")) > MAX_PENDING_SIGNAL_BYTES):
                websocket.send(json.dumps({"type": "error", "code": "peer_offline_queue_full"}))
            else:
                pending.append(outgoing)
                await self.ctx.storage.put(pending_key, pending)

        if kind == "hangup":
            await self.ctx.storage.deleteAlarm()
            await self.ctx.storage.delete("pending:" + room_id + ":" + room["caller_account_id"])
            await self.ctx.storage.delete("pending:" + room_id + ":" + room["callee_account_id"])
            await D1Store(self.env.DB).run(
                "UPDATE call_rooms SET status='ended',ended_at=? WHERE id=? AND status='active'",
                (datetime.now(timezone.utc).isoformat(), room_id),
            )
            websocket.close(1000, "Call ended")

    async def alarm(self):
        # First alarm closes unauthenticated handshakes; the next one expires the room.
        for websocket in self.ctx.get_websockets():
            attachment = websocket.deserializeAttachment() or {}
            if attachment.get("authenticated") is not True:
                websocket.close(1008, "Authentication timeout")

        room_id = await self.ctx.storage.get("room_id")
        room = await self.ctx.storage.get("room:" + room_id) if room_id else None
        if not room:
            return
        try:
            expiry = int(__import__("datetime").datetime.fromisoformat(
                room["expires_at"].replace("Z", "+00:00")
            ).timestamp())
        except Exception:
            for websocket in self.ctx.get_websockets():
                websocket.close(1011, "Invalid room expiry")
            return
        if expiry <= int(time.time()):
            for websocket in self.ctx.get_websockets():
                websocket.close(1008, "Call room expired")
            await self.ctx.storage.delete("pending:" + room_id + ":" + room["caller_account_id"])
            await self.ctx.storage.delete("pending:" + room_id + ":" + room["callee_account_id"])
            await D1Store(self.env.DB).run(
                "UPDATE call_rooms SET status='expired',ended_at=? WHERE id=? AND status='active'",
                (datetime.now(timezone.utc).isoformat(), room_id),
            )
            await self.ctx.storage.deleteAlarm()
        else:
            await self.ctx.storage.setAlarm(expiry * 1000)

    async def webSocketClose(self, websocket, code, reason, was_clean):
        # The hibernation API requires the server side to complete the close handshake.
        if 1000 <= code < 5000 and code not in (1004, 1005, 1006, 1015):
            websocket.close(code, reason)
        else:
            websocket.close()


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        parsed = urlparse(request.url)
        match = re.fullmatch(r"/calls/rooms/([a-f0-9]{32})/signal", parsed.path)
        if match:
            if request.method != "GET" or request.headers.get("Upgrade", "").lower() != "websocket":
                return Response("WebSocket upgrade required", status=426)
            namespace = getattr(self.env, "CALL_ROOMS", None)
            if namespace is None:
                return Response("Call signaling is not configured", status=503)
            room_id = match.group(1)
            stub = namespace.getByName(room_id)
            return await stub.fetch(request)
        return await asgi.fetch(app, request, self.env)

    async def queue(self, batch):
        queue_name = getattr(batch, "queue", "")
        converter = getattr(queue_name, "to_py", None)
        if callable(converter):
            queue_name = converter()
        debug = str(getattr(self.env, "DEBUG", "")).lower() == "true"

        for message in batch.messages:
            if queue_name == PROCESSING_QUEUE:
                await process_processing_message(message, self.env)
            elif queue_name == DELETION_QUEUE:
                completed = await process_deletion_message(
                    message,
                    self.env.DB,
                    self.env,
                )
                if debug:
                    print(
                        "SPEEDY LIVE deletion acknowledged"
                        if completed
                        else "SPEEDY LIVE deletion retried or discarded"
                    )
            else:
                message.ack()
                if debug:
                    print(f"SPEEDY LIVE ignored unknown queue: {queue_name}")

    async def scheduled(self, controller, env, ctx):
        now = datetime.now(timezone.utc).isoformat()
        await D1Store(env.DB).run(
            "UPDATE call_invitations SET status='expired' WHERE status='pending' AND expires_at<=?",
            (now,),
        )
        await D1Store(env.DB).run(
            "UPDATE call_rooms SET status='expired',ended_at=? WHERE status='active' AND expires_at<=?",
            (now, now),
        )
        repository = D1MediaRepository(env.DB)
        pending = await repository.pending_deletions(limit=100)
        debug = str(getattr(env, "DEBUG", "")).lower() == "true"
        if debug:
            print(f"SPEEDY LIVE deletion recovery found {len(pending)} pending job(s)")
        for item in pending:
            await env.MEDIA_DELETIONS.send(
                json.dumps({"media_id": item["media_id"]}),
                contentType="text",
            )

        processing_queue = getattr(env, "MEDIA_PROCESSING", None)
        if processing_queue is not None:
            processing_jobs = D1ProcessingJobRepository(env.DB)
            stale_before = (
                datetime.now(timezone.utc) - timedelta(minutes=15)
            ).isoformat()
            recovered = await processing_jobs.recover_stale_processing(stale_before)
            queued = await processing_jobs.list_queued_for_dispatch(limit=100)
            if debug:
                print(
                    f"SPEEDY LIVE processing recovery reset {recovered} stale job(s); "
                    f"found {len(queued)} queued job(s)"
                )
            for item in queued:
                await processing_queue.send(
                    json.dumps({
                        "type": "processing_job",
                        "job_id": item["id"],
                        "schema_version": 1,
                    }),
                    contentType="text",
                )
