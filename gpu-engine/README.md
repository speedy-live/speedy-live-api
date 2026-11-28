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
