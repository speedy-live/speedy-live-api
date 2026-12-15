"""Private HTTP boundary for SPEEDY LIVE GPU inference."""
import hmac
import os

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import Response

from .adapter import MODES
from .qualified_adapter import build_qualified_adapter
from .image_input import InvalidInferenceImage, validate_inference_image
from .video_input import InvalidInferenceVideo, validate_mp4_video

app = FastAPI(title="SPEEDY LIVE GPU Engine", version="0.2.0")

# No candidate implementation is shipped yet. Even if paths are configured, the
# runtime remains unavailable until an actual reviewed adapter is installed.
adapter = build_qualified_adapter(
    candidate=None,
    checkpoint_path=os.environ.get("SPEEDY_MODEL_CHECKPOINT"),
    report_path=os.environ.get("SPEEDY_MODEL_QUALIFICATION_REPORT"),
    policy_path=os.environ.get("SPEEDY_MODEL_QUALIFICATION_POLICY"),
)
MAX_IMAGE_BYTES = 12 * 1024 * 1024
MAX_VIDEO_BYTES = 64 * 1024 * 1024
ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp"}


def require_service_token(authorization: str | None = Header(default=None)):
    expected = os.environ.get("SPEEDY_ENGINE_SERVICE_TOKEN", "")
    if len(expected) < 32:
        raise HTTPException(status_code=503, detail="Internal service authentication is not configured")
    supplied = authorization or ""
    if not supplied.startswith("Bearer ") or not hmac.compare_digest(supplied[7:], expected):
        raise HTTPException(status_code=401, detail="Unauthorized")
    return True


async def _read_image(upload: UploadFile) -> bytes:
    content_type = (upload.content_type or "").lower().split(";", 1)[0].strip()
    if content_type not in ALLOWED_TYPES:
        raise HTTPException(status_code=415, detail="Only JPEG, PNG and WebP images are accepted")
    data = await upload.read(MAX_IMAGE_BYTES + 1)
    if not data or len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Each image must be between 1 byte and 12 MiB")
    try:
        validate_inference_image(data, content_type)
    except InvalidInferenceImage as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    return data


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
        "portrait_video_input": "MP4",
        "portrait_video_output": "MP4",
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
    try:
        source_data = await _read_image(source)
        identity_data = await _read_image(identity)
    finally:
        await source.close()
        await identity.close()

    try:
        output = await adapter.infer(mode=mode, source=source_data, identity=identity_data)
    except Exception:
        raise HTTPException(status_code=502, detail="Inference failed; no output was produced") from None
    if not output or len(output) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=502, detail="Inference returned an invalid output")
    try:
        validate_inference_image(output, "image/png")
    except InvalidInferenceImage:
        raise HTTPException(status_code=502, detail="Inference returned an invalid image") from None
    return Response(content=output, media_type="image/png", headers={
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    })


@app.post("/v1/portrait/animate")
async def animate_portrait(
    identity: UploadFile = File(...),
    driving_video: UploadFile = File(...),
    _auth: bool = Depends(require_service_token),
):
    """Animate a real identity photo using a driving video; output is a video, not a still."""
    status = await adapter.status()
    if not status.loaded or "face" not in status.qualified_modes:
        raise HTTPException(status_code=503, detail="Portrait animation has no installed, qualified face model")

    try:
        identity_data = await _read_image(identity)
        content_type = (driving_video.content_type or "").lower().split(";", 1)[0].strip()
        if content_type != "video/mp4":
            raise HTTPException(status_code=415, detail="The driving video must be an MP4 file")
        video_data = await driving_video.read(MAX_VIDEO_BYTES + 1)
        if not video_data or len(video_data) > MAX_VIDEO_BYTES:
            raise HTTPException(status_code=413, detail="The driving video must be between 1 byte and 64 MiB")
        try:
            validate_mp4_video(video_data)
        except InvalidInferenceVideo as exc:
            raise HTTPException(status_code=415, detail=str(exc)) from exc
    finally:
        await identity.close()
        await driving_video.close()

    try:
        output = await adapter.animate_portrait(
            identity_image=identity_data,
            driving_video=video_data,
        )
    except Exception:
        raise HTTPException(status_code=502, detail="Portrait animation failed; no video was produced") from None

    if not output or len(output) > MAX_VIDEO_BYTES:
        raise HTTPException(status_code=502, detail="Portrait animation returned an invalid video")
    try:
        validate_mp4_video(output)
    except InvalidInferenceVideo:
        raise HTTPException(status_code=502, detail="Portrait animation returned an invalid MP4 video") from None
    return Response(content=output, media_type="video/mp4", headers={
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "Content-Disposition": 'inline; filename="speedy-live-portrait.mp4"',
    })
