"""Customer-owned private photo endpoints."""
from pathlib import PurePath

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response

from .security import customer_account
from .config import MAX_UPLOAD_BYTES
from . import media_service, media_storage
from .media_validation import validate_image

router = APIRouter(prefix="/media", tags=["private media"])


def public_asset(asset: dict) -> dict:
    result = {k: asset[k] for k in (
        "id", "original_filename", "mime_type", "byte_size", "sha256",
        "created_at", "deleted_at"
    )}
    result["consent_active"] = bool(asset["consent_active"])
    return result


@router.post("", status_code=201)
async def upload_photo(
    file: UploadFile = File(...),
    consent: bool = Form(...),
    account: dict = Depends(customer_account),
):
    if not consent:
        raise HTTPException(status_code=400, detail="Explicit photo-processing consent is required.")
    filename = PurePath(file.filename or "photo").name[:180]
    declared_type = (file.content_type or "").lower()
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    await file.close()
    try:
        mime_type, width, height = validate_image(data, declared_type)
    except ValueError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    asset = media_service.create_asset(account["id"], filename, mime_type, data)
    return public_asset(asset) | {"width": width, "height": height}


@router.get("")
def list_photos(account: dict = Depends(customer_account)):
    return {"items": [public_asset(item) for item in media_service.list_assets(account["id"])]}


@router.get("/{media_id}")
def get_photo(media_id: str, account: dict = Depends(customer_account)):
    asset = media_service.get_asset(account["id"], media_id)
    if not asset or asset["deleted_at"]:
        raise HTTPException(status_code=404, detail="Photo not found")
    return public_asset(asset)


@router.get("/{media_id}/content")
def get_photo_content(media_id: str, account: dict = Depends(customer_account)):
    asset = media_service.get_asset(account["id"], media_id)
    if not asset or asset["deleted_at"] or not asset["consent_active"]:
        raise HTTPException(status_code=404, detail="Photo not found")
    try:
        data = media_storage.read_private(asset["storage_key"])
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Photo content not found") from exc
    return Response(
        content=data,
        media_type=asset["mime_type"],
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "inline; filename=photo",
        },
    )


@router.delete("/{media_id}")
def delete_photo(media_id: str, account: dict = Depends(customer_account)):
    if not media_service.delete_asset(account["id"], media_id):
        raise HTTPException(status_code=404, detail="Photo not found")
    return {"message": "Photo deleted and processing consent withdrawn."}
