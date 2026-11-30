import pytest
from PIL import Image, ImageDraw

from geometry_pipeline import (
    FaceLandmarks, GeometryError, LandmarkSmoother, align_face,
    composite_candidate, cosine_identity_similarity, normalize_image,
)


def landmarks():
    return FaceLandmarks.from_mapping({
        "left_eye": [30, 35], "right_eye": [70, 35], "nose": [50, 55],
        "left_mouth": [38, 75], "right_mouth": [62, 75],
    }, 100, 100)


def test_normalize_applies_rgb_and_size_limit():
    image = Image.new("RGBA", (300, 200), (10, 20, 30, 100))
    result = normalize_image(image, 128)
    assert result.mode == "RGB"
    assert result.size == (128, 85)


def test_face_alignment_returns_requested_size():
    image = Image.new("RGB", (100, 100), "white")
    draw = ImageDraw.Draw(image)
    draw.ellipse((20, 20, 80, 90), fill="gray")
    result = align_face(image, landmarks(), 128)
    assert result.size == (128, 128)
    assert result.mode == "RGB"


def test_rejects_missing_or_out_of_bounds_landmarks():
    with pytest.raises(GeometryError, match="Missing"):
        FaceLandmarks.from_mapping({"left_eye": [1, 1]}, 100, 100)
    with pytest.raises(GeometryError, match="outside"):
        FaceLandmarks.from_mapping({
            "left_eye": [-1, 1], "right_eye": [70, 35], "nose": [50, 55],
            "left_mouth": [38, 75], "right_mouth": [62, 75],
        }, 100, 100)


def test_landmark_smoother_reduces_single_frame_jump():
    smoother = LandmarkSmoother(alpha=0.5)
    assert smoother.update([0, 0]) == (0.0, 0.0)
    assert smoother.update([10, 10]) == (5.0, 5.0)
    with pytest.raises(GeometryError, match="length changed"):
        smoother.update([1, 2, 3])


def test_compositor_preserves_source_outside_mask():
    source = Image.new("RGB", (32, 32), "black")
    candidate = Image.new("RGB", (32, 32), "white")
    mask = Image.new("L", (32, 32), 0)
    ImageDraw.Draw(mask).rectangle((8, 8, 24, 24), fill=255)
    result = composite_candidate(source, candidate, mask, blur_radius=0)
    assert result.getpixel((0, 0)) == (0, 0, 0)
    assert result.getpixel((16, 16)) == (255, 255, 255)


def test_identity_similarity_requires_nonzero_matching_vectors():
    assert cosine_identity_similarity([1, 0], [1, 0]) == pytest.approx(1.0)
    assert cosine_identity_similarity([1, 0], [0, 1]) == pytest.approx(0.0)
    with pytest.raises(GeometryError, match="zero"):
        cosine_identity_similarity([0, 0], [1, 0])
