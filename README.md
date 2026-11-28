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
- Queue consumer and scheduled recovery for pending media deletion.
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
- Photo-to-human animation inference, qualified models/weights, GPU scheduling and processing jobs.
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
- The API staging Worker target is `speedy-live-api-staging-v2` on the `staging-organization` branch. Cloudflare Workers Builds is connected to this branch; a push may trigger its configured staging build/deployment. Verify the resulting deployment and bindings in Cloudflare before using the Worker. The customer and admin Pages staging deployments must be verified separately.
- After correcting the Cloudflare Git integration's production branch to `staging-organization`, this documentation-only commit can serve as a fresh push trigger. It does not change runtime code or prove deployment success.
- Do not create or change production resources without explicit owner approval.
- Keep credentials, tokens, private keys, customer photos, databases and model weights out of these public repositories.
- Cloudflare Pages is for static frontends; Python inference/GPU hosting requires a separate deployment and cost decision.
