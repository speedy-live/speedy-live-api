"""Content-based validation for untrusted GPU inference image inputs."""
import io
import warnings

from PIL import Image, Image.DecompressionBombError, ImageFile, UnidentifiedImageError

ALLOWED_TYPES = {
    "image/jpeg": "JPEG",
    "image/png": "PNG",
    "image/webp": "WEBP",
}
MAX_IMAGE_PIXELS = 40_000_000


class InvalidInferenceImage(ValueError):
    """Raised when uploaded bytes are not a safe, supported image."""


def validate_inference_image(data: bytes, declared_type: str) -> tuple[int, int]:
    if declared_type not in ALLOWED_TYPES:
        raise InvalidInferenceImage("Only JPEG, PNG and WebP images are accepted.")
    if not data:
        raise InvalidInferenceImage("Image content is empty.")
    previous_truncated = ImageFile.LOAD_TRUNCATED_IMAGES
    ImageFile.LOAD_TRUNCATED_IMAGES = False
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                image.verify()
            with Image.open(io.BytesIO(data)) as image:
                if image.format != ALLOWED_TYPES[declared_type]:
                    raise InvalidInferenceImage("Image bytes do not match the declared content type.")
                width, height = image.size
                if width < 1 or height < 1 or width * height > MAX_IMAGE_PIXELS:
                    raise InvalidInferenceImage("Image dimensions exceed the supported limit.")
                if getattr(image, "n_frames", 1) != 1:
                    raise InvalidInferenceImage("Animated images are not accepted.")
                image.load()
                return width, height
    except InvalidInferenceImage:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as exc:
        raise InvalidInferenceImage("The uploaded file is not a valid, safe image.") from exc
    finally:
        ImageFile.LOAD_TRUNCATED_IMAGES = previous_truncated
