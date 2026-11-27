# SPEEDY LIVE — Backend API

This repository is reserved for the private backend/API and AI processing services.

## Intended responsibilities
- Authentication, account roles, email verification and authorization.
- Private media upload, storage, retrieval and deletion.
- Consent and privacy enforcement.
- Job lifecycle, processing queues and engine adapters.
- Portrait animation inference, later full-body inference.
- Live-call signaling/streaming services and recording workflows.
- Auditing, rate limits, quotas, monitoring and operational health.

## Security boundary
The API is the security authority. It must verify the authenticated user and role on every protected request. Customer and admin routes/data must be separated server-side. Do not trust a role, owner ID, media ID, or permission supplied only by the browser.

Never commit secrets, customer photos/audio/video, database files, model weights, private keys, or production data.

## Source preservation and migration status
The existing backend foundation remains in the original repository, branch `ai-backend-foundation`. It includes FastAPI authentication foundations, engine contracts, consent/media storage services and tests. It is not yet a complete production API: media service HTTP routes/auth integration, durable production storage, background deletion worker, operational controls and real model inference remain unfinished.

The current repository is public. For that reason, backend source code is deliberately NOT copied here until this repository is made private and its visibility is verified. Do not deploy this repository as a working API yet.

## Hosting
The Python/FastAPI backend is a separate service; Cloudflare Pages is not a Python inference host. GPU hosting/model installation is a separate decision and must not incur cost without explicit approval.

## Deployment policy
Use an isolated staging API first. Production remains untouched until tests, security review, privacy controls and owner approval are complete.
