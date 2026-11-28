# Private media staging foundation

## Implemented
- Authenticated customer-only photo upload.
- Explicit, versioned per-photo processing consent stored in SQLite.
- JPEG, PNG and WebP image validation using Pillow.
- 10 MiB upload cap and 40-megapixel image cap.
- Rejects invalid files, content-type mismatches and animated images.
- Random storage object keys; original filenames are metadata only.
- Private local filesystem storage outside the static/web root, with restrictive directory/file permissions.
- Customer-scoped list, metadata, content retrieval and deletion.
- Consent withdrawal hides the asset and revokes consent immediately.
- Physical deletion is placed in a retryable queue; an operator can run `python scripts/process_media_deletions.py` to retry pending cleanup.
- SHA-256 integrity digest stored with metadata.
- No customer photo is used for model training.

## API
- `POST /media` multipart form: `file` plus `consent=true`.
- `GET /media` lists the authenticated customer's active assets.
- `GET /media/{media_id}` returns owned metadata.
- `GET /media/{media_id}/content` returns the owned image bytes with private no-store headers.
- `DELETE /media/{media_id}` withdraws consent and queues private object deletion.

## Staging-only storage warning
The current adapter writes to a local filesystem directory configured by `SPEEDY_PRIVATE_MEDIA_DIR` (default `/var/lib/speedy-live/private-media`). This is not durable shared object storage. Do not deploy this version to ephemeral/serverless hosting or real customer traffic. Before production, replace it with a private object-storage adapter, encryption at rest, malware scanning, quotas, backups/retention policy, audit events and signed/authorized delivery. Never put this directory under a static frontend's public folder.
