"""Private HTTP boundary for SPEEDY LIVE GPU inference."""
import hmac
import os
from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import Response
from .adapter import MODES
from .qualified_adapter import build_qualified_adapter
from .image_input import InvalidInferenceImage, validate_inference_image

app = FastAPI(title="SPEEDY LIVE GPU Engine", version="0.1.0")

# No candidate implementation is shipped yet. Even if paths are configured, the
# runtime remains unavailable until an actual reviewed adapter is installed.
adapter = build_qualified_adapter(
    candidate=None,
    checkpoint_path=os.environ.get("SPEEDY_MODEL_CHECKPOINT"),
    report_path=os.environ.get("SPEEDY_MODEL_QUALIFICATION_REPORT"),
    policy_path=os.environ.get("SPEEDY_MODEL_QUALIFICATION_POLICY"),
)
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
    qualified = tuple(mode for mode in status.qualified_modes if mode in MODES)
    ready = bool(status.loaded and qualified and status.model_name and status.model_version)
    return {
        "ready": ready,
        "status": "qualified" if ready else "foundation_only",
        "model_name": status.model_name,
        "model_version": status.model_version,
        "qualified_modes": list(qualified),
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
    inputs = []
    try:
        for upload in (source, identity):
            content_type = (upload.content_type or "").lower().split(";", 1)[0].strip()
            if content_type not in ALLOWED_TYPES:
                raise HTTPException(status_code=415, detail="Only JPEG, PNG and WebP images are accepted")
            data = await upload.read(MAX_IMAGE_BYTES + 1)
            if not data or len(data) > MAX_IMAGE_BYTES:
                raise HTTPException(status_code=413, detail="Each input image must be between 1 byte and 12 MiB")
            try:
                validate_inference_image(data, content_type)
            except InvalidInferenceImage as exc:
                raise HTTPException(status_code=415, detail=str(exc)) from exc
            inputs.append(data)
    finally:
        await source.close()
        await identity.close()

    try:
        output = await adapter.infer(mode=mode, source=inputs[0], identity=inputs[1])
    except Exception:
        raise HTTPException(status_code=502, detail="Inference failed; no output was produced") from None
    if not output or len(output) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=502, detail="Inference returned an invalid output")
    try:
        validate_inference_image(output, "image/png")
    except InvalidInferenceImage:
        raise HTTPException(status_code=502, detail="Inference returned an invalid image") from None
    return Response(content=output, media_type="image/png", headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
