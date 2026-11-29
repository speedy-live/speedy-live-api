# SPEEDY LIVE — Self-hosted Live Calling and Recording

Status: architecture specification only. No live calling or recording service is deployed by this document.

## Ownership requirement
The target is a SPEEDY LIVE-operated media stack. Do not use a third-party calling SDK, hosted recording API, or external media-processing vendor. Signaling, session authorization, recording control, storage lifecycle, and operations are owned by SPEEDY LIVE.

## Calling architecture
- Browser camera/microphone capture uses user permission and explicit start/stop controls.
- A SPEEDY LIVE signaling service authenticates short-lived session tickets, creates rooms, enforces participant limits, and exchanges WebRTC offer/answer/ICE messages.
- WebRTC carries encrypted real-time audio/video. For reliable connectivity across restrictive networks, operate our own TURN relay (for example, a separately audited self-hosted coturn deployment); do not depend on a public third-party TURN service.
- The media server/SFU is a separate later component if multi-party routing, server-side transformation, or server-side recording is required. A signaling WebSocket alone does not carry or transform media.
- The AI video pipeline must be inserted into the media graph only after a mode is qualified. Browser camera preview is not AI transformation.

## Recording architecture
- Recording must be explicit, visible to every participant, and consented to before capture begins.
- A recording controller issues a short-lived recording authorization tied to a room, participants, purpose, and expiry.
- The media plane captures the authorized streams. A recording worker segments media, applies size/time limits, finalizes container metadata, and verifies the output.
- Store recordings in private object storage controlled by SPEEDY LIVE. No public object URLs. Use scoped, expiring download authorization.
- Retention, deletion, user export, audit events, encryption-at-rest, and abuse response are mandatory.
- Never record by silently enabling browser MediaRecorder or by treating a camera preview as a recording.

## Phased implementation
1. Define authenticated room/session and consent contracts.
2. Build and test a standalone signaling service.
3. Operate and test our own TURN infrastructure.
4. Add one-to-one WebRTC calls.
5. Add explicit recording authorization and recording worker.
6. Add private storage, retention and deletion.
7. Add SFU only when multi-party/server-side processing requirements justify it.
8. Integrate qualified AI processing into the media plane and measure end-to-end latency.

## Security requirements
Short-lived signed tickets; no user identity from query parameters; origin checks; per-account and per-IP rate limits; room membership authorization on every message; strict message schema and size limits; no logging of SDP/ICE credentials or media; explicit recording indicators; session revocation; bounded queues; encrypted transport; and operational audit logs.

## Deployment boundary
These are independently operated services and are not Cloudflare Pages/Workers applications. They need a controlled compute host and network, TLS, secrets, monitoring, backups and incident procedures. No infrastructure has been purchased or deployed in this change.
