"""Strict image validation for customer photo uploads."""
import io
from PIL import Image, UnidentifiedImageError
from .config import MAX_IMAGE_PIXELS, MAX_UPLOAD_BYTES

ALLOWED = {
    "image/jpeg": {"JPEG"},
    "image/png": {"PNG"},
    "image/webp": {"WEBP"},
}


def validate_image(data: bytes, declared_type: str) -> tuple[str, int, int]:
    if not data or len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("Photo must be between 1 byte and 10 MiB.")
    if declared_type not in ALLOWED:
        raise ValueError("Only JPEG, PNG and WebP photos are accepted.")
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.verify()
        with Image.open(io.BytesIO(data)) as image:
            fmt = image.format
            width, height = image.size
            if fmt not in ALLOWED[declared_type]:
                raise ValueError("The file content does not match its image type.")
            if width < 1 or height < 1 or width * height > MAX_IMAGE_PIXELS:
                raise ValueError("Photo dimensions are invalid or too large.")
            if getattr(image, "n_frames", 1) != 1:
                raise ValueError("Animated images are not accepted yet.")
            return declared_type, width, height
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("The uploaded file is not a valid image.") from exc
