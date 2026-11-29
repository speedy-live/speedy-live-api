import io

import pytest
from PIL import Image

from app.image_input import InvalidInferenceImage, validate_inference_image


def image_bytes(fmt="PNG", size=(32, 24)):
    buffer = io.BytesIO()
    Image.new("RGB", size, "white").save(buffer, format=fmt)
    return buffer.getvalue()


@pytest.mark.parametrize(("fmt", "mime"), [
    ("JPEG", "image/jpeg"),
    ("PNG", "image/png"),
    ("WEBP", "image/webp"),
])
def test_accepts_supported_real_image_bytes(fmt, mime):
    assert validate_inference_image(image_bytes(fmt), mime) == (32, 24)


def test_rejects_mime_spoofing():
    with pytest.raises(InvalidInferenceImage, match="do not match"):
        validate_inference_image(image_bytes("PNG"), "image/jpeg")


def test_rejects_non_image_bytes():
    with pytest.raises(InvalidInferenceImage):
        validate_inference_image(b"not an image", "image/png")


def test_rejects_animated_webp_or_gif_payload():
    buffer = io.BytesIO()
    frames = [Image.new("RGB", (8, 8), color) for color in ("red", "blue")]
    frames[0].save(buffer, format="WEBP", save_all=True, append_images=frames[1:], duration=100, loop=0)
    with pytest.raises(InvalidInferenceImage, match="Animated"):
        validate_inference_image(buffer.getvalue(), "image/webp")


def test_rejects_unsupported_mime():
    with pytest.raises(InvalidInferenceImage, match="Only JPEG"):
        validate_inference_image(image_bytes(), "image/gif")
