# SPEEDY LIVE API implementation status

This document describes source code present on `staging-organization`. It does not claim that the API has been deployed or passed all integration tests.

## Implemented in the local FastAPI staging service

- FastAPI application with health and readiness endpoints.
- SQLite-backed customer accounts.
- Password hashing, registration, email verification and sign-in.
- Short-lived HS256 bearer tokens, logout revocation and protected identity routes.
- Separate customer and administrator identity checks.
- Trusted administrator provisioning through a controlled operator script; no public admin signup.
- Database-backed failed-login throttling and verification-resend limits.
- Customer-owned photo upload, listing, content retrieval and deletion.
- Explicit photo-processing consent, image validation and private local staging storage.
- Retryable local media-deletion workflow.

## Implemented in the Cloudflare Worker source

- Python Worker entrypoint and FastAPI ASGI adapter.
- D1 account, media metadata and deletion-queue adapters.
- R2 private media storage adapter.
- Queue consumer for media deletion and scheduled recovery of pending deletion records.
- Worker-side authentication, customer/admin role checks and token revocation.
- Worker readiness checks for D1, R2 and Web Crypto.
- Worker end-to-end smoke-test script covering login, role separation, D1 metadata, R2 upload/read/delete and Queue cleanup.

These are implementation claims based on source code. The local Worker integration workflow must pass before treating the D1/R2/Queue path as verified.

## Not implemented or not yet qualified

- Production deployment, production database/backups and operational recovery.
- Configured and tested production-grade email delivery/outbox and monitoring.
- Password reset, MFA, refresh tokens and complete abuse/rate-limit coverage.
- Malware scanning, quotas, retention policy automation and a complete privacy operations workflow.
- Real photo-to-human animation inference, qualified model/weights, GPU scheduling and processing jobs.
- WebRTC signaling, live calling, recording, playback and download.
- Complete administrator API and dashboard operations, audit trail, customer support and system controls.
- Full security review, load testing and mobile/browser compatibility qualification.

## Validation status

- Python unit tests and Worker package/integration checks are defined in `.github/workflows/staging-tests.yml`.
- The Worker smoke test is designed to exercise local D1, R2 and Queue bindings.
- Do not call the backend production-ready until the latest workflow run is confirmed successful and remaining security/operational checks are complete.
- A successful `/health` response proves liveness only. It does not prove animation, calling, email delivery or production readiness.

## Deployment restrictions

- The three application repositories are staging development repositories and have not been deployed to Cloudflare staging.
- Do not connect this API to real customer workloads.
- Do not deploy to production or modify production resources without explicit owner approval.
- Keep JWT and email credentials in hosting secrets, never in Git or public frontend build variables.
- Keep customer photos, databases, tokens, private keys and model weights out of the public repositories.
