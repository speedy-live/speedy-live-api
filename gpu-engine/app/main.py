"""Private HTTP boundary for SPEEDY LIVE GPU inference."""
import hmac
import os
from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import Response
from .adapter import MODES, adapter

app = FastAPI(title="SPEEDY LIVE GPU Engine", version="0.1.0")
MAX_IMAGE_BYTES = 12 * 1024 * 1024
ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp"}


def require_service_token(authorization: str | None = Header(default=None)):
    expected = os.environ.get("SPEEDY_ENGINE_SERVICE_TOKEN", "")
    if len(expected) < 32:
        raise HTTPException(status_code=503, detail="Internal service authentication is not configured")
    supplied = authorization or ""
    if not supplied.startswith("Bearer ") or not hmac.compare_digest(supplied[7:], expected):
        raise HTTPException(status_code=401, detail="Unauthorized")
    return True


@app.get("/health")
async def health():
    return {"status": "ok", "service": "speedy-live-gpu-engine"}


@app.get("/ready")
async def ready(_auth: bool = Depends(require_service_token)):
    status = await adapter.status()
    return {
        "ready": status.loaded and bool(status.qualified_modes),
        "status": "qualified" if status.loaded and status.qualified_modes else "foundation_only",
        "model_name": status.model_name,
        "model_version": status.model_version,
        "qualified_modes": list(status.qualified_modes),
        "reason": status.reason,
    }


@app.get("/v1/capabilities")
async def capabilities(_auth: bool = Depends(require_service_token)):
    status = await adapter.status()
    qualified = tuple(mode for mode in status.qualified_modes if mode in MODES)
    return {
        "engine": "SPEEDY LIVE owned GPU inference",
        "available": bool(status.loaded and qualified),
        "qualified_modes": list(qualified),
        "planned_modes": [mode for mode in MODES if mode not in qualified],
        "model_name": status.model_name,
        "model_version": status.model_version,
        "reason": status.reason,
    }


@app.post("/v1/inference")
async def inference(
    mode: str,
    source: UploadFile = File(...),
    identity: UploadFile = File(...),
    _auth: bool = Depends(require_service_token),
):
    if mode not in MODES:
        raise HTTPException(status_code=422, detail="Unsupported swap mode")
    status = await adapter.status()
    if not status.loaded or mode not in status.qualified_modes:
        raise HTTPException(status_code=503, detail="This mode has no installed, qualified inference model")
    if source.content_type not in ALLOWED_TYPES or identity.content_type not in ALLOWED_TYPES:
        raise HTTPException(status_code=415, detail="Only JPEG, PNG and WebP images are accepted")
    source_bytes = await source.read(MAX_IMAGE_BYTES + 1)
    identity_bytes = await identity.read(MAX_IMAGE_BYTES + 1)
    if not source_bytes or not identity_bytes or len(source_bytes) > MAX_IMAGE_BYTES or len(identity_bytes) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Each input image must be between 1 byte and 12 MiB")
    try:
        output = await adapter.infer(mode=mode, source=source_bytes, identity=identity_bytes)
    except Exception:
        raise HTTPException(status_code=502, detail="Inference failed; no output was produced") from None
    if not output or len(output) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=502, detail="Inference returned an invalid output")
    return Response(content=output, media_type="image/png", headers={"Cache-Control": "no-store"})
