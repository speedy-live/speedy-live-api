# SPEEDY LIVE GPU deployment runbook

This runbook prepares a future deployment. It does not provision a server, create an account, download model weights, or incur hosting charges.

## Current deployment gate

The repository contains only the GPU HTTP boundary and an unavailable default adapter. There is no approved inference model, no model weights, no GPU host, and no configured `ENGINE_BASE_URL`. Therefore:

- Do not connect this service to customer traffic.
- Do not set any product mode to qualified.
- Do not expose the inference service to the public internet.
- Do not upload customer images for testing.
- Do not add model weights, API tokens, or customer media to Git.

## Required decisions before a paid host is started

1. Choose a GPU host and region after comparing hourly price, storage charges, egress, idle billing, and shutdown controls.
2. Set an explicit spending ceiling and an automatic shutdown/idle policy.
3. Confirm the selected model and every required checkpoint, detector, face-analysis component, dependency, and dataset have terms permitting the intended commercial use.
4. Define a private network path from the Cloudflare Worker to the GPU service. If private connectivity is unavailable, use a narrowly allow-listed HTTPS ingress with authentication and rate limits; never expose an unauthenticated inference endpoint.
5. Provision private persistent model storage. Keep model files outside the container image and outside Git.

No host should be created until the owner explicitly approves the provider and spending limit.

## Runtime configuration

The GPU service expects:

- `SPEEDY_ENGINE_SERVICE_TOKEN`: a random secret of at least 32 characters. Generate a different secret for each environment and store it only in the GPU host's secret manager.
- Port `8090` inside the container.
- A private mounted model directory at `/srv/speedy-engine/models` for a future approved adapter. The current service does not load models from this directory.

The Cloudflare Worker expects matching secrets:

- `ENGINE_BASE_URL`: HTTPS base URL reachable from the Worker; no trailing slash is required.
- `ENGINE_SERVICE_TOKEN`: the exact same environment-specific bearer secret.

Never put either token in frontend code, a public Pages variable, a URL, a GitHub commit, or logs. Rotate both sides together if exposed.

## Container build and smoke checks

Build from the repository root:

```sh
docker build -t speedy-live-gpu-engine:staging ./gpu-engine
```

Run locally for boundary testing only:

```sh
docker run --rm -p 127.0.0.1:8090:8090 \
  -e SPEEDY_ENGINE_SERVICE_TOKEN='replace-with-a-long-random-secret' \
  speedy-live-gpu-engine:staging
```

Liveness should work without credentials:

```sh
curl -fsS http://127.0.0.1:8090/health
```

Readiness and capabilities require the bearer token. With the current unavailable adapter, readiness must remain false and capabilities must report no qualified modes:

```sh
curl -i http://127.0.0.1:8090/ready \
  -H 'Authorization: Bearer replace-with-a-long-random-secret'

curl -fsS http://127.0.0.1:8090/v1/capabilities \
  -H 'Authorization: Bearer replace-with-a-long-random-secret'
```

Expected current state: `ready: false`, `status: foundation_only`, and an empty `qualified_modes` list. This is the safe result until a real adapter and licensed weights pass evaluation.

## Security and operations checklist

Before any remote deployment:

- Run the GPU engine test suite and container build in CI.
- Use a non-root container user (already configured in the Dockerfile).
- Restrict inbound traffic to the API control plane; block direct browser access.
- Terminate TLS at a trusted ingress and disable redirects on authenticated internal calls.
- Keep request bodies bounded; current image upload limit is 12 MiB per image and 40 million pixels.
- Keep request/response bodies, bearer tokens, and image contents out of application logs.
- Use encrypted persistent storage for model assets and restrict shell access.
- Configure health monitoring, GPU memory/temperature monitoring, disk alerts, and automatic shutdown.
- Verify cancellation, timeouts, retries, crash recovery, and deletion behavior.
- Test with synthetic or explicitly consented evaluation images only.
- Keep customer media in the private media-storage path; never use a public object bucket.

## Model qualification gate

A model adapter must be implemented and reviewed separately. Qualification is per mode, not global. For each mode (photo, face, body, movement, full), record:

- Model name, exact version/commit, checkpoint hashes, and license/source URLs.
- License and commercial-use approval for every checkpoint and dependency.
- GPU model, VRAM, driver, CUDA/runtime versions, and container digest.
- Evaluation-set provenance and consent records.
- Identity preservation, geometry, occlusion, lighting, artifact, and temporal-stability results as applicable.
- P50/P95 latency, sustained throughput, peak VRAM, concurrency, and failure rates.
- Cancellation, timeout, retry, and output-validation results.
- Reviewer, test date, and explicit approval for that one mode.

Only after review should the adapter return `loaded=True` and list that specific mode in `qualified_modes`. A successful container start or HTTP health check is not evidence that AI inference works.

## Qualification evidence and runtime gate

The runtime gate in `app/qualified_adapter.py` requires three private mounted
files: the exact model checkpoint, a qualification report, and an independently
approved metric policy. The report's model SHA-256 must match the mounted
checkpoint byte-for-byte. Evaluation must identify a consent-verified,
commercially licensed, identity-disjoint held-out dataset and independent
review. Only modes that pass every approved metric bound and are supported by
the loaded adapter are exposed.

The current `app.main` deliberately installs no candidate model adapter.
Mounting evidence files alone cannot turn inference on. An actual adapter must
be implemented, reviewed and configured before any mode can become available.
Never generate an approval report from training loss or synthetic benchmark
results.

## Running owned research training

The manual workflow `Owned engine GPU training (operator-dispatched)` expects:
- a self-hosted GitHub Actions runner labelled `self-hosted, linux, x64, gpu`;
- compatible CUDA drivers and preinstalled CUDA-enabled PyTorch, torchvision and Pillow;
- separate paired-image, identity-image and landmark-annotation datasets on the runner's private disk;
- manifests stored within their respective dataset roots;
- a steward-signed provenance registry available at a private runner path; and
- GitHub Actions secret `SPEEDY_DATA_PROVENANCE_KEY` (at least 32 bytes).

The workflow writes research checkpoints only to
`/srv/speedy-live/research-runs/<run-id>`. It does not upload dataset content,
registries, signing keys or checkpoint weights to GitHub. Do not register a
GPU runner or start paid compute until the owner has approved the hardware,
region, access policy and spending limit.
