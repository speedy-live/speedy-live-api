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

Request-scoped asynchronous D1 and private R2 adapter modules are now present at `app/cloudflare_d1.py` and `app/cloudflare_media_storage.py`. Contract tests are in `tests/test_cloudflare_adapters.py`. They are isolated adapters only: current authentication/media routes still use SQLite and local filesystem storage. Do not add a Worker entrypoint or deploy until those routes are refactored to use the request-scoped bindings and the migration tests pass.

A FastAPI/Queue Worker entrypoint scaffold now exists at `worker.py`. Its Queue handler consumes deletion messages, uses D1 to resolve the opaque object key, deletes from R2, records completion, and retries transient failures. The example Wrangler configuration includes a bounded consumer and dead-letter queue. The entrypoint is deliberately not yet deployable because the HTTP app still uses local SQLite/filesystem storage and SMTP sockets; those must be replaced before enabling it.

## Initial D1 schema

A D1-compatible initial schema is prepared at `migrations/0001_initial.sql`. It defines accounts, email verification, login throttling, token revocation, per-photo consent, media metadata and the deletion queue. It is a schema migration only; the application repository still uses SQLite locally and has not yet been switched to D1.

## Required migration before deploying the API

The currently passing API staging implementation uses local SQLite and a private local filesystem directory. Neither is the final durable Worker storage design. Do not deploy it to Workers and do not accept real customer photos on it.

Before API deployment:
1. Replace the SQLite account/media store with an asynchronous D1 repository.
2. Replace local file storage with a private R2 adapter.
3. Move deletion retries to a durable Queue/Workflow consumer.
4. Configure JWT secrets as Worker secrets. Replace the current SMTP/smtplib sender with an approved Workers-compatible email provider adapter before enabling registration; SMTP sockets are not supported by the Worker runtime. Never put secrets in source files or VITE_ variables.
5. Apply D1 migrations and indexes.
6. Configure exact customer/admin CORS origins.
7. Test registration, verification, role separation, photo ownership, consent withdrawal, deletion retries and failure handling against Cloudflare local bindings.
8. Verify the admin hostname has Access protection before publishing it.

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
