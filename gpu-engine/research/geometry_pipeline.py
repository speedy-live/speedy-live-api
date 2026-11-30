"""Deterministic image geometry primitives for the owned research pipeline.

This module does not detect faces or estimate landmarks. It accepts landmarks
from a separately qualified, locally hosted detector and fails closed when
those landmarks are missing or invalid. No media is uploaded or transmitted.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable, Mapping

from PIL import Image, ImageDraw, ImageFilter, ImageOps


class GeometryError(ValueError):
    pass


@dataclass(frozen=True)
class Point:
    x: float
    y: float


@dataclass(frozen=True)
class FaceLandmarks:
    left_eye: Point
    right_eye: Point
    nose: Point
    left_mouth: Point
    right_mouth: Point

    @classmethod
    def from_mapping(cls, value: Mapping[str, Iterable[float]], width: int, height: int):
        names = ("left_eye", "right_eye", "nose", "left_mouth", "right_mouth")
        points = {}
        for name in names:
            raw = value.get(name)
            if not isinstance(raw, (list, tuple)) or len(raw) != 2:
                raise GeometryError(f"Missing or invalid {name} landmark.")
            x, y = float(raw[0]), float(raw[1])
            if not math.isfinite(x) or not math.isfinite(y) or not (0 <= x < width and 0 <= y < height):
                raise GeometryError(f"{name} landmark is outside the image.")
            points[name] = Point(x, y)
        if math.dist((points["left_eye"].x, points["left_eye"].y),
                     (points["right_eye"].x, points["right_eye"].y)) < 2:
            raise GeometryError("Eye landmarks are too close to align reliably.")
        return cls(**points)


def normalize_image(image: Image.Image, max_side: int = 2048) -> Image.Image:
    """Apply EXIF orientation, convert to RGB, and cap dimensions."""
    if max_side < 64:
        raise GeometryError("max_side must be at least 64 pixels.")
    result = ImageOps.exif_transpose(image).convert("RGB")
    if min(result.size) < 32:
        raise GeometryError("Image is too small for geometry processing.")
    result.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    return result


def _solve3(matrix, values):
    rows = [list(map(float, row)) + [float(value)] for row, value in zip(matrix, values)]
    for col in range(3):
        pivot = max(range(col, 3), key=lambda row: abs(rows[row][col]))
        if abs(rows[pivot][col]) < 1e-9:
            raise GeometryError("Landmarks do not define a stable alignment transform.")
        rows[col], rows[pivot] = rows[pivot], rows[col]
        scale = rows[col][col]
        rows[col] = [item / scale for item in rows[col]]
        for row in range(3):
            if row == col:
                continue
            factor = rows[row][col]
            rows[row] = [rows[row][i] - factor * rows[col][i] for i in range(4)]
    return [rows[i][3] for i in range(3)]


def align_face(image: Image.Image, landmarks: FaceLandmarks, output_size: int = 256) -> Image.Image:
    """Affine-align a face using left eye, right eye and nose landmarks.

    Coordinates must be measured on the supplied image. This routine performs
    geometry only; it does not claim to find a face or preserve identity.
    """
    if output_size < 64 or output_size > 1024:
        raise GeometryError("output_size must be between 64 and 1024.")
    src = [(landmarks.left_eye.x, landmarks.left_eye.y),
           (landmarks.right_eye.x, landmarks.right_eye.y),
           (landmarks.nose.x, landmarks.nose.y)]
    size = float(output_size)
    dst = [(0.32 * size, 0.38 * size),
           (0.68 * size, 0.38 * size),
           (0.50 * size, 0.57 * size)]
    matrix = [[x, y, 1.0] for x, y in src]
    a, b, c = _solve3(matrix, [p[0] for p in dst])
    d, e, f = _solve3(matrix, [p[1] for p in dst])
    det = a * e - b * d
    if abs(det) < 1e-9:
        raise GeometryError("Alignment transform is singular.")
    ia, ib = e / det, -b / det
    id_, ie = -d / det, a / det
    ic = -(ia * c + ib * f)
    iff = -(id_ * c + ie * f)
    return ImageOps.exif_transpose(image).convert("RGB").transform(
        (output_size, output_size),
        Image.Transform.AFFINE,
        (ia, ib, ic, id_, ie, iff),
        resample=Image.Resampling.BICUBIC,
        fillcolor=(0, 0, 0),
    )


class LandmarkSmoother:
    """Exponential temporal smoothing for a stable, ordered landmark vector."""
    def __init__(self, alpha: float = 0.65):
        if not 0 < alpha <= 1:
            raise GeometryError("alpha must be in (0, 1].")
        self.alpha = alpha
        self._previous: tuple[float, ...] | None = None

    def reset(self):
        self._previous = None

    def update(self, values: Iterable[float]) -> tuple[float, ...]:
        current = tuple(float(value) for value in values)
        if not current or not all(math.isfinite(value) for value in current):
            raise GeometryError("Landmark vector must contain finite values.")
        if self._previous is None:
            self._previous = current
        elif len(current) != len(self._previous):
            raise GeometryError("Landmark vector length changed; reset tracking.")
        else:
            self._previous = tuple(
                self.alpha * new + (1 - self.alpha) * old
                for old, new in zip(self._previous, current)
            )
        return self._previous


def composite_candidate(source: Image.Image, candidate: Image.Image, mask: Image.Image,
                        blur_radius: float = 3.0) -> Image.Image:
    """Blend a generated candidate only inside a supplied soft mask."""
    if source.size != candidate.size or source.size != mask.size:
        raise GeometryError("Source, candidate and mask dimensions must match.")
    if blur_radius < 0 or blur_radius > 32:
        raise GeometryError("blur_radius must be between 0 and 32.")
    base = source.convert("RGB")
    generated = candidate.convert("RGB")
    alpha = mask.convert("L")
    if blur_radius:
        alpha = alpha.filter(ImageFilter.GaussianBlur(blur_radius))
    return Image.composite(generated, base, alpha)


def cosine_identity_similarity(reference: Iterable[float], output: Iterable[float]) -> float:
    """Compare embeddings supplied by a separately qualified identity encoder."""
    left, right = tuple(map(float, reference)), tuple(map(float, output))
    if not left or len(left) != len(right):
        raise GeometryError("Identity embeddings must have equal non-zero dimensions.")
    if not all(math.isfinite(v) for v in left + right):
        raise GeometryError("Identity embeddings must be finite.")
    norm_l = math.sqrt(sum(v * v for v in left))
    norm_r = math.sqrt(sum(v * v for v in right))
    if norm_l < 1e-12 or norm_r < 1e-12:
        raise GeometryError("Identity embedding has zero magnitude.")
    return sum(a * b for a, b in zip(left, right)) / (norm_l * norm_r)
