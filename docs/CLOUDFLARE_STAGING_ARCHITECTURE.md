# SPEEDY LIVE — Cloudflare staging deployment design

This document records the intended Cloudflare-native deployment. It does not create resources or deploy anything.

## Target layout

- Customer UI: Cloudflare Pages project `speedy-live-website-staging`, built from `speedy-live/speedy-live-website` branch `staging-organization`.
- Admin UI: separate Cloudflare Pages project `speedy-live-admin-staging`, built from `speedy-live/speedy-live-admin` branch `staging-organization`. Protect its hostname with Cloudflare Access as well as API administrator role checks.
- API: Python Worker `speedy-live-api-staging`, using FastAPI through Cloudflare's ASGI entrypoint.
- Structured data: D1 database binding `DB`.
- Private photo objects: R2 bucket binding `MEDIA`; the bucket must not be public.
- Deletion/processing work: Cloudflare Queues or Workflows, with retry and dead-letter handling.

## Cloudflare runtime adapters

The Worker-specific application uses request-scoped asynchronous D1 and private R2 adapters. Password PBKDF2, token SHA-256 digests and JWT HMAC signatures use Cloudflare Web Crypto through the Python FFI, avoiding OpenSSL-dependent Python crypto calls in Pyodide. Local unit tests use standard-library fallback implementations:
- `app/cloudflare_d1.py` — D1 binding access and JavaScript-proxy conversion.
- `app/cloudflare_media_storage.py` — private R2 object put/get/delete.
- `app/d1_account_store.py` — D1 account, verification-token, login-throttle and token-revocation operations.
- `app/d1_media_repository.py` — ownership-scoped media metadata and consent records.
- `app/media_deletion_consumer.py` — idempotent Queue deletion with retry tracking.
- `worker.py` — FastAPI fetch, Queue consumer and five-minute recovery handler.

The existing local-development application remains SQLite/local-filesystem based. Cloudflare requests are routed to the separate `app/cloudflare_app.py`; the local application has not been changed.

## Initial D1 schema

A D1-compatible initial schema is prepared at `migrations/0001_initial.sql`. It defines accounts, email verification, login throttling, token revocation, per-photo consent, media metadata and the deletion queue. It is a schema migration only; the application repository still uses SQLite locally and has not yet been switched to D1.

## Worker application integration

The Worker routes HTTP requests to `app/cloudflare_app.py`. Implemented Worker endpoints include customer registration/verification/login/logout, customer and admin identity checks, and customer-owned photo upload/list/metadata/content/delete. They use D1 and R2 rather than local SQLite or filesystem storage.

Transactional email uses an asynchronous, provider-neutral HTTP adapter. Configure:
- `EMAIL_API_URL`: provider endpoint that accepts the documented JSON payload.
- `EMAIL_FROM`: verified sender identity.
- `EMAIL_API_KEY`: Worker secret; never commit it.

The adapter sends an HTTP POST with Bearer authorization and JSON fields `from`, `to` (array), `subject`, and `text`. The chosen email provider must support this contract. Registration remains disabled until all three settings exist. If delivery fails, the new unverified account is deleted. A resend endpoint also uses the D1 rate limits.

CORS is restricted to exact origins in `ALLOWED_ORIGINS`, with credentials enabled. Set only the real staging Pages hostnames; do not use wildcard origins.

The D1/R2 routes, email adapter and role checks have unit/contract tests. GitHub Actions also starts the Python Worker locally with simulated D1/R2/Queue bindings and verifies FastAPI health, a real D1 query, and Web Crypto SHA-256/HMAC/PBKDF2. This local runtime smoke test passes. It does not connect to a real Cloudflare account or real email provider. Python Workers are currently documented by Cloudflare as beta; validate the dependency bundle (including Pillow) with `pywrangler dev` before creating a staging deployment.

## Deployment gates still open

1. Create the staging D1 database, private R2 bucket, deletion queue and dead-letter queue.
2. Replace the placeholder D1 ID in a real, uncommitted `wrangler.jsonc`; keep the example template in Git.
3. Apply `migrations/0001_initial.sql` to the staging database.
4. Set `JWT_SECRET` and `EMAIL_API_KEY` as Worker secrets. Set `EMAIL_API_URL`, `EMAIL_FROM`, and exact `ALLOWED_ORIGINS` as Worker variables.
5. Confirm the chosen email provider accepts the documented HTTP payload and test real verification delivery.
6. The CI pipeline already runs `uv sync` and `uv run pywrangler dev` against local bindings. Next, extend that local test to exercise D1 migrations, authenticated upload/download/delete, Queue retries, and Pillow image validation end-to-end.
7. Test registration, verification, login, logout, customer/admin role separation, photo ownership, consent withdrawal, R2 reads, Queue deletion retries and CORS against local bindings.
8. Verify the admin hostname has Cloudflare Access protection before publishing it.
9. Keep the customer UI and admin UI on separate Pages projects; no production deployment without explicit approval.

## Resource names (staging only)

- Worker: `speedy-live-api-staging`
- D1: `speedy-live-staging-db`
- R2: `speedy-live-staging-media`
- Queue: `speedy-live-media-deletions-staging`

These are proposed names only. No Cloudflare resources have been created and no IDs or secrets are present in this repository.

## Official platform compatibility

Cloudflare documents FastAPI support in Python Workers through `workers.asgi.entrypoint(app)`. Python Workers can access D1, R2, Queues and other platform resources through bindings. This makes a Cloudflare-native API possible, but the current local SQLite/filesystem adapter must be replaced before deployment.

References:
- https://developers.cloudflare.com/workers/languages/python/packages/fastapi/
- https://developers.cloudflare.com/d1/examples/query-d1-from-python-workers/
- https://developers.cloudflare.com/workers/platform/storage-options/

## Production restriction

This is staging architecture only. Keep the existing production branch untouched. No production deployment or paid resource creation without explicit owner approval.
