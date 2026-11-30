"""Small deterministic metrics; these are diagnostics, not qualification thresholds."""
from __future__ import annotations

import math
from typing import Iterable


class MetricError(ValueError):
    pass


def landmark_normalized_error(reference: Iterable[float], predicted: Iterable[float],
                              face_diagonal: float) -> float:
    ref, pred = tuple(map(float, reference)), tuple(map(float, predicted))
    if not ref or len(ref) != len(pred) or len(ref) % 2:
        raise MetricError("Landmark arrays must be matching x/y coordinate vectors.")
    if face_diagonal <= 0 or not math.isfinite(face_diagonal):
        raise MetricError("face_diagonal must be positive and finite.")
    if not all(math.isfinite(v) for v in ref + pred):
        raise MetricError("Landmark coordinates must be finite.")
    distances = [math.hypot(ref[i] - pred[i], ref[i + 1] - pred[i + 1])
                 for i in range(0, len(ref), 2)]
    return sum(distances) / len(distances) / face_diagonal


def temporal_jitter(frames: Iterable[Iterable[float]]) -> float:
    """Mean per-coordinate absolute frame-to-frame change; lower is smoother."""
    vectors = [tuple(map(float, frame)) for frame in frames]
    if len(vectors) < 2 or not vectors[0]:
        raise MetricError("At least two non-empty landmark frames are required.")
    width = len(vectors[0])
    if any(len(frame) != width for frame in vectors):
        raise MetricError("All frames must have the same landmark vector length.")
    if not all(math.isfinite(v) for frame in vectors for v in frame):
        raise MetricError("Landmark frames must contain finite values.")
    deltas = [abs(vectors[i][j] - vectors[i - 1][j])
              for i in range(1, len(vectors)) for j in range(width)]
    return sum(deltas) / len(deltas)


def psnr(reference: Iterable[float], output: Iterable[float], data_range: float = 2.0) -> float:
    """PSNR for equally sized normalized pixel arrays; infinity means exact match."""
    ref, pred = tuple(map(float, reference)), tuple(map(float, output))
    if not ref or len(ref) != len(pred):
        raise MetricError("Pixel arrays must have equal non-zero lengths.")
    if data_range <= 0 or not math.isfinite(data_range):
        raise MetricError("data_range must be positive and finite.")
    if not all(math.isfinite(v) for v in ref + pred):
        raise MetricError("Pixel values must be finite.")
    mse = sum((a - b) ** 2 for a, b in zip(ref, pred)) / len(ref)
    if mse == 0:
        return math.inf
    return 10 * math.log10((data_range * data_range) / mse)
