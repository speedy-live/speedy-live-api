# SPEEDY LIVE Standalone Signaling Prototype

This folder contains an isolated FastAPI prototype used for signaling security experiments and regression tests. It is not the production deployment target. The Cloudflare deployment path is the hibernatable `CallRoomDurableObject` class in the API Worker entrypoint `worker.py`, routed through the `CALL_ROOMS` Durable Object binding. Accepted-call rooms and participant ownership are stored in D1.

## Implemented prototype scope
- Internal room creation protected by a high-entropy service-to-service bearer secret.
- Exactly two distinct account identifiers per room.
- Short-lived, HMAC-signed, single-use participant tickets with strict claim validation.
- WebSocket signaling for WebRTC offer, answer, ICE and hangup messages.
- Room membership enforcement, authentication timeout, message-size and rate limits.
- Expired-room cleanup and a configurable active-room ceiling.
- No SDP/ICE/media payload logging.

## Explicit limitations — not production-ready
Room records, active sockets and consumed ticket nonces are held in process memory. A process restart loses all rooms and ticket-use history; multiple replicas do not share state. Before production, implement durable room/session state and distributed presence/nonce coordination, authenticated call invitation and acceptance through the main API, abuse controls, operational monitoring, TLS, TURN relay, load testing and a security review.

This service only exchanges signaling messages. It does not transport/relay audio or video, perform AI transformations, or record calls. A WebRTC media path needs TURN for restrictive networks; server-side AI effects and recording need a separate SFU/media pipeline, which is not implemented here.

## Configuration
- `SPEEDY_LIVE_INTERNAL_TOKEN`: high-entropy secret shared only with the trusted SPEEDY LIVE API backend.
- `SPEEDY_LIVE_TICKET_SECRET`: independent HMAC signing secret, at least 32 bytes.
- `SPEEDY_LIVE_ALLOWED_ORIGINS`: comma-separated exact browser origins.
- `SPEEDY_LIVE_ROOM_TTL_SECONDS`: optional room lifetime, default 900 seconds (60–3600).
- `SPEEDY_LIVE_MAX_ACTIVE_ROOMS`: optional process-local active room ceiling, default 5000 (1–50000).

Do not commit secrets. Use TLS at the service boundary. Never expose the internal room-creation endpoint to browsers; it must only be reachable by the trusted API backend.

## Local development
Install `requirements.txt` in an isolated environment, set both secrets, then run:

```sh
uvicorn app:app --host 127.0.0.1 --port 8788
```

`GET /health` is a liveness check and does not claim media readiness. `POST /internal/rooms` creates a room for exactly two distinct account IDs. Each participant connects to `/v1/rooms/{room_id}/signal` and sends an auth message as the first WebSocket frame within five seconds.

The service must not be exposed publicly until persistent state, distributed coordination, authenticated invitation/acceptance, TLS, TURN, abuse controls, monitoring, load testing and security review are complete.
