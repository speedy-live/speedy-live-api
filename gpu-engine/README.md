# SPEEDY LIVE GPU inference service

This is the separately deployed, self-operated inference plane. It is intentionally separate from the Cloudflare Worker: Workers authenticate accounts and authorize consented jobs; this service owns GPU model loading and inference.

## Current status

This service is a secure integration boundary, **not yet a swap model**. It starts in a fail-closed state, reports `foundation_only`, and refuses inference. It must never return an input frame or generated placeholder as if a swap occurred.

## Run locally

Python 3.11+:

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
export SPEEDY_ENGINE_SERVICE_TOKEN='replace-with-a-long-random-secret'
uvicorn app.main:app --host 127.0.0.1 --port 8090
```

- `GET /health` is a process liveness check.
- `GET /ready` reports model readiness and remains not-ready until a qualified adapter is installed.
- `GET /v1/capabilities` lists the five product modes and explicitly distinguishes planned from qualified.
- `POST /v1/inference` is deliberately unavailable until an adapter is installed.

All non-health endpoints require the internal bearer token. Keep this service on a private network; do not expose it directly to browsers. The API control plane must authorize customer, identity ownership and consent before forwarding any request.

## Model adapter contract

Implement an adapter conforming to `app.adapter.InferenceAdapter`. It must load legally usable model weights from a private mounted model directory, validate input dimensions and limits, execute real inference on the configured GPU, and return a validated encoded image. Never put model weights, customer media, tokens or credentials in Git.

Before reporting any mode as qualified, run a consented evaluation set covering identity preservation, facial geometry, occlusion, lighting, motion, temporal flicker, output integrity, latency, sustained throughput, GPU memory, concurrency, cancellation and failure recovery. Qualification is per mode; do not enable all five because one mode passes.

## Safety

Only process media for which the API has verified explicit consent from the person depicted. Do not support non-consensual impersonation, deceptive fraud, or sexualized image manipulation. Do not train on customer photos without separate, explicit opt-in consent.

## Runtime qualification gate

The runtime now wraps any future real adapter with a fail-closed evidence gate
(`app/qualified_adapter.py`). It hashes the exact mounted checkpoint, validates
the qualification report against a separately approved policy, and intersects
the evidence-approved modes with the modes actually loaded by the candidate
adapter. Missing files, symlinks, malformed JSON, hash mismatches, missing
independent review, or an unapproved mode close the gate.

The shipped service deliberately supplies no candidate adapter, so it remains
unavailable even if report files are mounted. A real, reviewed adapter still
has to be implemented to load the approved architecture/checkpoint and perform
actual GPU inference. Qualification reports and policies are not self-issued by
the training job; independent evaluation and policy approval are separate steps.

## Private GPU training workflow

`.github/workflows/owned-engine-gpu-training.yml` is a manual, operator-dispatched
workflow. It requires a self-hosted runner labelled `gpu`, a CUDA-enabled
PyTorch/torchvision environment, private local dataset paths, a steward-signed
provenance registry, and the GitHub Actions secret
`SPEEDY_DATA_PROVENANCE_KEY`. It trains the three current research components
(paired-image reconstruction baseline, identity encoder and five-point landmark
regressor) and writes research-only checkpoints to the runner's private
`/srv/speedy-live/research-runs/<run-id>` directory.

The workflow intentionally does not upload photos, manifests, provenance
registries, signing keys or model weights as GitHub artifacts. It records
checkpoint hashes and private runner output paths only. No GPU runner or
training data is provisioned by this repository. The workflow cannot be run
successfully until the operator provisions the labelled runner and the required
private datasets. Research checkpoints do not enable customer modes.


## CUDA runtime image (GPU deployment foundation)

`Dockerfile.cuda` is the CUDA-enabled counterpart to the lightweight CPU
smoke-test image. It starts from a CUDA 12.4 / cuDNN 9 PyTorch runtime image,
keeps the service non-root, and provides the GPU-enabled PyTorch runtime needed
by a future owned model adapter. Build it with:

```sh
docker build -f gpu-engine/Dockerfile.cuda -t speedy-live-engine:cuda gpu-engine
```

Run it on a host with a compatible NVIDIA driver and NVIDIA Container Toolkit,
passing the private service token and mounting model assets read-only. The
container alone does not create a GPU, supply model weights, or enable inference;
`/ready` remains not-ready until a real adapter and independently approved
qualification evidence are installed.


## GPU host deployment template

`compose.cuda.yml` is a private-host deployment template for the CUDA image.
It binds the service to loopback only, runs as the non-root engine user, drops
Linux capabilities, mounts model assets read-only, and reserves NVIDIA GPUs.
It requires Docker Compose with NVIDIA Container Toolkit support.

On the GPU host, set `SPEEDY_ENGINE_SERVICE_TOKEN` to a random secret of at
least 32 characters and `SPEEDY_MODEL_DIRECTORY` to a private directory, then
run:

```sh
docker compose -f compose.cuda.yml up -d --build
```

The service is not exposed directly to the internet. A separately secured
Cloudflare Tunnel or equivalent HTTPS ingress must forward to loopback port
8090; configure the API Worker secrets `ENGINE_BASE_URL` and
`ENGINE_SERVICE_TOKEN` with that HTTPS hostname and the same random token.
Never place either secret in Git. The shipped adapter remains unavailable until
a real model implementation and independently approved qualification assets
are installed; the example mount paths alone do not enable inference.
