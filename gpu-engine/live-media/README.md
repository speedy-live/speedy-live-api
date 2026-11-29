# SPEEDY LIVE Live Media Signaling

This is a separate, self-hosted signaling service foundation. It is not a Cloudflare Worker or Pages application and is not deployed by the API workflow.

## Scope of this prototype
- Authenticated internal room creation using a shared service-to-service secret.
- Two participant slots per room.
- Short-lived HMAC-signed participant tickets.
- WebSocket signaling for WebRTC offer, answer and ICE messages.
- Strict message validation, room membership checks, bounded message size and per-connection rate limiting.
- No SDP/ICE/media payload logging.

## Explicit limitations
This prototype stores rooms and active sockets in process memory. Restarting the service loses rooms; multiple replicas do not share state. It is not production-ready until a durable room/session store, distributed presence, abuse controls, observability and deployment hardening are implemented.

This service only exchanges signaling messages. It does not relay media, perform AI transformations, or record calls. WebRTC peer connectivity requires a separately operated TURN relay for restrictive networks. Server-side AI video processing and recording require a media server/SFU pipeline, which is not implemented here.

## Configuration
- `SPEEDY_LIVE_INTERNAL_TOKEN`: high-entropy secret shared only with the trusted SPEEDY LIVE API backend.
- `SPEEDY_LIVE_TICKET_SECRET`: independent high-entropy signing secret, at least 32 bytes.
- `SPEEDY_LIVE_ALLOWED_ORIGINS`: comma-separated exact browser origins.
- `SPEEDY_LIVE_ROOM_TTL_SECONDS`: optional room lifetime, default 900 seconds.

Do not commit secrets. Use TLS at the service boundary. Internal room creation must only be reachable by the trusted API backend.

## Local development
Install `requirements.txt` in an isolated environment, set both secrets, then run:
`uvicorn app:app --host 127.0.0.1 --port 8788`

The endpoint `GET /health` is a process liveness check and reveals no secrets. `POST /internal/rooms` creates a room for exactly two distinct account IDs. Each participant connects to `/v1/rooms/{room_id}/signal` and sends an auth message as the first WebSocket frame within five seconds.

The service must not be exposed publicly until persistent state, distributed coordination, TLS, rate limits, monitoring, operational secrets and security review are complete.
