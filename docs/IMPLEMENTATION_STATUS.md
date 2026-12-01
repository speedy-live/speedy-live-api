# SPEEDY LIVE implementation status

This status describes source code on the API repository's `main` branch. It distinguishes implemented software from deployed infrastructure and qualified AI capabilities.

## Implemented API and control-plane software

- FastAPI local service and Cloudflare Python Worker entrypoint.
- D1-backed customer accounts, password hashing, email verification, bearer authentication, token revocation and customer/admin role separation.
- Customer-owned private photo upload, listing, retrieval, deletion and consent withdrawal.
- Identity manifests with account ownership, content hashes, timezone-aware consent timestamps and requested-mode validation.
- Durable processing-job records, queue submission/consumer, retries, cancellation, progress, private result storage and owner-scoped result retrieval.
- GPU service capability discovery and internal bearer authentication.
- Fail-closed image inference API: unsupported modes, missing models and unqualified modes cannot return fabricated output.
- Consent, ownership and source-media checks before processing dispatch.
- WebRTC call invitation/signaling foundations, room tickets and short-lived TURN credentials when configured. This is not a transformed live video call or a complete media transport.
- Privacy-safe admin engine, identity and processing summaries.
- Administrator customer listing/search, account suspension/reactivation, pagination and durable audit events (migration `0006_admin_audit_events.sql`).
- Privacy-minimal administrator processing-job inspection, with status filtering and no source-media IDs, identity IDs or storage keys.
- Cloudflare local Worker package checks and private GPU container build checks.

## Customer website (`staging-organization` branch)

- Authenticated customer registration, email verification and login.
- Private photo upload/library, local camera preview/capture and explicit photo/identity consent.
- Identity registration/deletion and ownership-aware library actions.
- Processing request form, qualified-mode gating, job polling, cancellation and completed-result download.
- All five modes remain visibly unavailable unless the backend advertises qualified model weights.

## Admin dashboard (`staging-organization` branch)

- Protected administrator sign-in with server-side role verification.
- Engine and infrastructure status, processing totals and identity inventory summaries.
- Customer search, paginated customer list, suspend/reactivate controls.
- Administrator audit history and recent processing-job inspection with status filtering.
- No administrator endpoint returns customer photographs or identity manifests.

## AI model status — not production-ready

- The owned GPU HTTP service is an integration boundary, not a trained identity-transformation model.
- Research contains trainable experimental architectures, dataset/provenance validation, paired-image training, landmark and identity-encoder training, diagnostic metrics and synthetic benchmarking. A manual workflow is prepared for a self-hosted CUDA runner and keeps dataset files, signing keys and checkpoint weights off GitHub artifacts.
- Research weights are not production weights. No independently evaluated and qualified production checkpoint is currently present.
- The qualification-report validator is integrated into a fail-closed runtime adapter wrapper. It verifies the exact mounted checkpoint hash, independent evaluation evidence and separately approved metric policy, then intersects approved modes with modes loaded by a candidate adapter. No candidate inference adapter or approved checkpoint is installed, so the shipped service remains unavailable.
- No customer-facing mode should be marked available until an owned model has been trained on lawful, consented data, evaluated on identity-disjoint held-out data, independently reviewed, and connected to a qualified runtime on GPU infrastructure.
- Face/body/video transformation and transformed live calls are therefore not yet delivered.

## Remaining deployment and operational work

- Apply migration `0006_admin_audit_events.sql` to the actual staging D1 database before using the new audit endpoints.
- Confirm Cloudflare Worker deployment, secrets, D1/KV/Queue bindings, email provider and custom domain settings in the actual staging account.
- Provision and verify the self-operated GPU host, private network, service token, storage mount, monitoring and recovery.
- Supply consented/licensed training and held-out evaluation datasets and GPU compute.
- Implement and review a real model adapter, complete independent model qualification, connect the live media pipeline and perform end-to-end device testing.
- Complete security/privacy review, abuse controls, retention/deletion operations, accessibility and load testing.

## Validation and deployment policy

- API CI: Python tests, compilation, local D1 migration/seed and Worker smoke tests, plus private GPU container build.
- Customer and admin CI: TypeScript production builds on their `staging-organization` branches.
- A green CI build validates source compilation/tests only. It does not prove Cloudflare deployment, live email, GPU availability or AI output quality.
- No production deployment or external GPU provisioning is performed by these source changes.
- Never commit customer photos, personal manifests, credentials, private keys or model weights.
