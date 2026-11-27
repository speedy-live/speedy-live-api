# API implementation status

This branch contains an intentionally small FastAPI service shell only.

## Implemented
- FastAPI application entry point.
- `GET /health` liveness endpoint.
- `GET /ready` explicit capability/readiness report.
- Optional exact-origin CORS configuration using `SPEEDY_ALLOWED_ORIGINS`.

## Not implemented
- Customer registration, email verification, login, sessions, password reset, MFA.
- Admin provisioning, admin login, role enforcement, audit trail.
- Private photo/audio upload, consent records, ownership checks, deletion lifecycle.
- Animation inference, model loading, GPU scheduling, full-body animation.
- WebRTC/live calling, recording, playback, download.
- Durable database, queues, object storage, rate limits, quotas, monitoring.

Do not connect customer or admin frontends to this API for real workloads yet.
Do not deploy as a production service. A successful `/health` response is not
evidence that the AI engine or customer features work.
