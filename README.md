# SPEEDY LIVE — Backend API

This repository contains the SPEEDY LIVE backend API. **Cloudflare Workers is the API deployment platform.** The existing GitHub-to-Cloudflare connection watches the `main` branch. The current `wrangler.jsonc` targets the staging Worker `speedy-live-api-staging-v2` and staging D1 database `speedy-live-staging-db`; commits merged or pushed to `main` trigger the configured Worker deployment. Development branches such as `owned-live-signaling` run their own GitHub checks and do not change the main-branch Worker. Confirm the target environment before any future production deployment. The repository deploy script runs `wrangler d1 migrations apply DB --remote` before `uv run pywrangler deploy`, so schema changes are applied before the Worker starts using them. The Cloudflare Workers Build deploy command must use `npm run deploy` for this ordering.

The Worker uses Cloudflare D1 and the configured storage/queue bindings. The local FastAPI/SQLite path is used for development and tests. No third-party AI transformation provider is part of the target architecture.

## Implemented in source

- FastAPI health and readiness endpoints.
- Customer registration, email verification and sign-in.
- Salted PBKDF2-HMAC-SHA256 password hashing.
- 30-minute HS256 bearer tokens, logout revocation and protected identity routes.
- Separate customer and administrator identity checks.
- Trusted administrator provisioning through a controlled local script; no public admin signup.
- Database-backed failed-login throttling and verification-resend limits.
- Authenticated customer photo upload, listing, metadata/content retrieval and deletion.
- Explicit per-photo consent, image validation and private local staging storage.
- Retryable local media-deletion workflow.
- Cloudflare Worker entrypoint and FastAPI ASGI adapter.
- D1 account/media/deletion repository adapters and configured private media storage for staging photo uploads.
- Cloudflare Queue consumers for media deletion and GPU processing jobs, with scheduled recovery for pending work.
- Durable customer-owned processing jobs, status/progress history, cancellation and private result retrieval.
- Customer call invitations, accept/reject/cancel lifecycle, D1-backed call rooms and short-lived participant tickets.
- Cloudflare Durable Object WebSocket signaling with hibernation, participant authorization, offer/answer/ICE/hangup routing and per-connection limits.
- Consent-checked job dispatch, private HTTPS GPU capability discovery, per-mode fail-closed qualification and bounded retry handling.
- Worker-side auth, role checks, token revocation and readiness checks.
- GitHub Actions unit and local Worker integration workflow.

## Owned call invitation and signaling foundation

The Cloudflare Worker now contains the first authenticated call lifecycle:

- `POST /calls/invitations` — invite a different, active, verified customer account.
- `GET /calls/invitations` — list invitations and any accepted room ID for the authenticated customer.
- `POST /calls/invitations/{id}/accept` — atomically accept the pending invitation and create a 15-minute D1 call-room record.
- `POST /calls/invitations/{id}/reject` and `DELETE /calls/invitations/{id}` — reject or cancel pending invitations.
- `GET /calls/ice-config` — return configured public STUN URLs and short-lived, account-bound TURN REST credentials. The `TURN_SHARED_SECRET` never leaves the Worker.
- `GET /calls/rooms/{room_id}/ticket` — issue a room- and account-scoped, single-use 2-minute ticket.
- `GET /calls/rooms/{room_id}/signal` with `Upgrade: websocket` — routes to the room's `CallRoomDurableObject`. The client sends the ticket in its first WebSocket message, not in the URL.

The `CALL_ROOMS` Durable Object binding coordinates each room with hibernatable WebSockets. Configure `STUN_URLS`, `TURN_URLS` and the secret `TURN_SHARED_SECRET` to enable ICE/TURN; TURN credentials are generated with a bounded TTL (60–3600 seconds, default 600). The standalone website only receives the short-lived credential, never the shared secret. D1 migrations create invitation and room records and enforce that a room can only be created for the matching accepted invitation. Hangup ends the D1 room; scheduled maintenance expires stale invitations and rooms.

This is a signaling foundation, not a finished calling product. A separate draft customer website PR adds gated invitation controls and a peer-to-peer WebRTC client; preview mode and the calling feature flag remain disabled. Public STUN configuration, an owned TURN relay, cross-network call qualification, media transport verification, recording and playback remain outstanding. API responses deliberately report signaling availability separately from media transport readiness.

## Important validation limits

The presence of source code is not proof that the Cloudflare Worker integration works. The latest GitHub Actions run must pass, including the local D1/KV/Queue smoke test, before those bindings are treated as verified.

The current Worker smoke test covers customer/admin login, role separation, D1 metadata, KV upload/read/delete and Queue cleanup. It does not qualify the service for real customer workloads.

## Not implemented or not yet qualified

- Production deployment, production database/backups and operational recovery.
- Password reset, MFA, refresh tokens and comprehensive rate limiting.
- Durable email outbox, delivery retries and provider monitoring.
- Malware scanning, storage quotas and automated retention/deletion policy.
- Actual photo-to-human animation inference and qualified model weights. The queue/orchestration boundary is implemented, but no inference model is currently approved or installed.

## SPEEDY LIVE owned inference engine

The inference engine is a separate, self-operated GPU service; it is not executed inside the Cloudflare Worker. The Worker remains the authenticated control plane for accounts, consent, identity manifests and job authorization. The GPU service is responsible for model loading, identity preparation, frame inference, temporal consistency, output encoding and bounded job scheduling. It must never receive a job unless the API has verified the customer, identity ownership and active consent.

The five product modes are `photo`, `face`, `body`, `movement` and `full`. They are product contracts, not claims that inference is available. The default runtime therefore continues to report `foundation_only` and refuses processing until real model weights, a compatible GPU runtime and the qualification suite are installed.

### Qualification gates before enabling a mode

- Verify model provenance, license and permitted use; keep weights outside Git.
- Test identity consistency, face geometry, occlusion, lighting, fast motion and temporal flicker on a consented evaluation set.
- Benchmark end-to-end latency, sustained frames per second, GPU memory and concurrent sessions on the actual target GPU.
- Exercise cancellation, timeouts, backpressure, worker restart and failed-job cleanup.
- Pass privacy, authorization, retention and security tests. Do not log raw frames or expose another customer’s media.
- Enable each mode independently only after its own quality and performance thresholds pass.

### Processing queue and GPU service connection

The Cloudflare Worker adapter contains two queue integrations:

- `speedy-live-media-deletions-staging` for private media cleanup.
- `speedy-live-processing-jobs-staging` for consent-checked inference requests, with a dedicated dead-letter queue.

The processing consumer claims jobs atomically, rechecks customer ownership and consent, loads the customer's source and identity images from private staging storage, and calls the separately hosted GPU service over HTTPS. It stores validated output privately and exposes downloads only through the account-scoped API. Transient network/service failures are retried; a scheduled recovery task republishes undispatched queued jobs and recovers abandoned processing claims.

The API discovers GPU capability only through the authenticated internal endpoint `GET /v1/capabilities`. Configure the GPU endpoint and its high-entropy service token only in the eventual self-hosted API and private GPU service environments. Do not expose the GPU service to browsers or commit the token. The GPU adapter still defaults to unavailable, so processing submission returns 503 until a real model is installed and qualified.

Cloudflare KV is currently only a capped staging media store, not suitable as the final high-volume video/object-storage layer. Move customer media and generated outputs to private R2 object storage before broad customer workloads. Video jobs, streaming frames and live sessions are not enabled by this image-job pipeline.

### Cross-network calling release gate

Before enabling customer calls, complete [`docs/live-calling-cross-network-test-plan.md`](docs/live-calling-cross-network-test-plan.md) on real devices and networks. A passing GitHub build does not prove NAT traversal or media quality.

## Deployment boundary

The authenticated customer/admin API and WebSocket signaling entrypoint are deployed through the existing Cloudflare Worker integration from `main` (currently configured for the staging Worker). The signaling coordinator uses a Cloudflare Durable Object with hibernatable WebSockets and D1-backed accepted-call room records. The separate FastAPI signaling container under `gpu-engine/live-media/` remains a standalone prototype/reference and is not the Worker runtime. Cloudflare Workers and Durable Objects do not provide GPU inference or a TURN media relay. The GPU inference service remains a separate compute component with private authenticated access. No third-party face-swap API is required; hardware capacity and lawful model assets are still required.
- TURN relay configuration and full ICE connectivity qualification for restrictive networks.
- Server-side media relay/SFU, recording, playback and download.
- Complete administrator API operations, audit trail, customer support and platform controls.
- Full security review, load testing and mobile/browser compatibility qualification.

## Configuration

### Local FastAPI service

The local service uses these environment variables where applicable:

- `SPEEDY_JWT_SECRET` — required, at least 32 characters.
- `SPEEDY_ALLOWED_ORIGINS` — comma-separated exact frontend origins.
- `SPEEDY_DATABASE_PATH` — optional SQLite database path.
- `SPEEDY_PRIVATE_MEDIA_DIR` — optional private media directory.

Email delivery for the local service uses its configured SMTP settings. Never commit credentials.

### Cloudflare Worker

The Cloudflare Worker is the API runtime. The existing GitHub connection watches `main`; the current Wrangler configuration targets `speedy-live-api-staging-v2` and `speedy-live-staging-db`. Wrangler configuration and secrets must match the intended Cloudflare environment. Keep all credentials out of Git and frontend `VITE_*` variables.

## Deployment rules

- Cloudflare Workers is the deployment platform for the backend API. Preserve the existing `main`-branch automatic deployment connection.
- Do not push unfinished development work directly to `main`. Build and test on feature branches, review the pull request, then merge approved changes to `main` to trigger the existing deployment to the configured Worker (currently the staging Worker).
- GitHub Actions checks on feature branches are validation only; they do not deploy the main-branch Worker. Cloudflare preview builds may be separately enabled in the dashboard.
- The Cloudflare Durable Object signaling implementation is part of the API Worker source and will deploy to the configured Worker after approved changes are merged to `main`; it is not on the main-branch Worker while still on a feature branch.
- The GPU inference runtime is separate compute and is not deployed by the API Worker workflow.
- Do not use a third-party AI transformation API or hosted inference provider.
- Do not expose staging services to real customers.
- Keep credentials, tokens, private keys, customer photos, databases and model weights out of public repositories.
- Do not purchase or provision paid hosting/GPU resources without explicit owner approval.
