# SPEEDY LIVE — Backend API

This is the staging FastAPI backend foundation. It is not a production-ready API.

## Currently implemented on staging-organization
- FastAPI application and health/readiness endpoints.
- SQLite account records with salted PBKDF2-HMAC-SHA256 password hashes.
- Customer registration, email verification tokens and sign-in.
- 30-minute HS256 bearer tokens, with account status and role rechecked on protected requests.
- Separate customer identity and administrator identity routes.
- Logout endpoint with persistent access-token revocation; revoked JWTs are rejected.
- Authenticated customer-only photo upload/list/metadata/content/delete endpoints.
- Explicit per-photo consent, image validation and private local staging storage.
- Retryable private-media deletion queue and operator-run cleanup script.
- Trusted administrator provisioning through a controlled local script; no public admin signup endpoint.
- Database-backed failed-login throttling (five failures in a 15-minute window trigger a 15-minute block).
- Optional exact-origin CORS configuration.
- GitHub Actions tests for account verification, login, role separation and throttling.

## Not implemented yet
- Production database/migrations and backups.
- Password reset, logout/token revocation, refresh tokens, MFA and comprehensive rate limiting for registration/resend/verification.
- Durable email outbox, delivery retries and provider monitoring.
- Durable shared object storage, encryption at rest, malware scanning, quotas and automated retention/deletion scheduling.
- Processing jobs, GPU scheduling, real portrait/full-body inference, qualified model loader.
- WebRTC signaling/live calling, recording, playback and download.
- Complete administrator dashboard endpoints, audit trail, customer support and operational controls.
- Production deployment configuration and security review.

## Important deployment restrictions
- Do not expose this staging API to real customers.
- Configure `SPEEDY_JWT_SECRET` (at least 32 characters) and SMTP values only as hosting secrets; never commit them.
- Set `SPEEDY_ALLOWED_ORIGINS` to exact HTTPS frontend origins.
- SQLite is suitable only for this initial staging foundation, not a multi-instance production service.
- Admin provisioning script must be run only by a trusted operator on a controlled host.
- The repositories are intentionally public; never commit credentials, private customer data, photos, audio/video, databases or model weights.

## Source history
The original repository branch inspected during the source reconciliation contained research documents and a browser movement prototype, not the previously described FastAPI backend files. This API foundation is therefore being developed explicitly on this repository's staging branch rather than claiming an unverified migration.

## Hosting
The Python/FastAPI backend is a separate service. Cloudflare Pages hosts static frontends, not Python inference. GPU/model hosting requires a separate cost and licensing decision.
