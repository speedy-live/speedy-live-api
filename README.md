# SPEEDY LIVE — Backend API

This repository contains two separate staging execution paths:

1. A local FastAPI service using SQLite and private local media storage.
2. A Cloudflare Python Worker implementation using D1, KV and a Queue.

Neither path is production-ready. The Worker source is not deployed to Cloudflare.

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
- D1 account/media/deletion repository adapters and KV private media storage for capped staging photo uploads.
- Separate Cloudflare Queue consumers for media deletion and GPU processing jobs, with scheduled recovery for pending work.
- Durable customer-owned processing jobs, status/progress history, cancellation and private result retrieval.
- Consent-checked job dispatch, private HTTPS GPU capability discovery, per-mode fail-closed qualification and bounded retry handling.
- Worker-side auth, role checks, token revocation and readiness checks.
- GitHub Actions unit and local Worker integration workflow.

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

The Cloudflare Worker now uses two separate queues:

- `speedy-live-media-deletions-staging` for private media cleanup.
- `speedy-live-processing-jobs-staging` for consent-checked inference requests, with a dedicated dead-letter queue.

The processing consumer claims jobs atomically, rechecks customer ownership and consent, loads the customer's source and identity images from private staging storage, and calls the separately hosted GPU service over HTTPS. It stores validated output privately and exposes downloads only through the account-scoped API. Transient network/service failures are retried; a scheduled recovery task republishes undispatched queued jobs and recovers abandoned processing claims.

The API discovers GPU capability only through the authenticated internal endpoint `GET /v1/capabilities`. Configure `ENGINE_BASE_URL` as a private HTTPS endpoint and `ENGINE_SERVICE_TOKEN` as a Cloudflare Worker secret; use the same high-entropy token in the private GPU service environment as `SPEEDY_ENGINE_SERVICE_TOKEN`. Do not expose the GPU service to browsers or commit the token. The GPU adapter still defaults to unavailable, so processing submission returns 503 until a real model is installed and qualified.

Cloudflare KV is currently only a capped staging media store, not suitable as the final high-volume video/object-storage layer. Move customer media and generated outputs to private R2 object storage before broad customer workloads. Video jobs, streaming frames and live sessions are not enabled by this image-job pipeline.

### Deployment boundary

Cloudflare Worker/Pages are not GPU inference hardware. The GPU service must be deployed as a separately managed SPEEDY LIVE service, with private authenticated API access, health checks and explicit capacity limits. No third-party face-swap API is required; hardware capacity and lawful model assets are still required.
- WebRTC signaling, live calling, recording, playback and download.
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

The local Wrangler example documents the D1 binding `DB`, KV binding `MEDIA_KV`, Queue producer `MEDIA_DELETIONS`, and local-only `JWT_SECRET` / `ALLOWED_ORIGINS` variables.

Worker email delivery expects `EMAIL_API_URL`, `EMAIL_API_KEY`, and `EMAIL_FROM`. Configure these only as deployment secrets/variables after selecting and testing an email provider. Do not place secrets in Git or frontend `VITE_*` variables.

## Deployment restrictions

- Do not expose this staging API to real customers.
- The API staging Worker target is `speedy-live-api-staging-v2`, and Cloudflare Workers Builds deploys from this repository's `main` branch. Keep all code, dependencies, migrations and deployment configuration required by the Worker on `main`. Verify the resulting staging deployment and bindings in Cloudflare before using the Worker. The customer and admin Pages staging deployments must be verified separately.
- A push to `main` may trigger the configured staging Worker build/deployment. A successful GitHub commit alone does not prove Cloudflare deployment success.
- Do not create or change production resources without explicit owner approval.
- Keep credentials, tokens, private keys, customer photos, databases and model weights out of these public repositories.
- Cloudflare Pages is for static frontends; Python inference/GPU hosting requires a separate deployment and cost decision.
