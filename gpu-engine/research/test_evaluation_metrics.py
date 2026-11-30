import math
import pytest

from evaluation_metrics import (
    MetricError, landmark_normalized_error, psnr, temporal_jitter,
)


def test_landmark_error_is_normalized_by_face_diagonal():
    assert landmark_normalized_error([0, 0, 10, 10], [0, 0, 12, 10], 20) == pytest.approx(0.05)


def test_temporal_jitter_measures_mean_frame_change():
    assert temporal_jitter([[0, 0], [2, 4], [4, 8]]) == pytest.approx(3.0)


def test_psnr_exact_match_and_error():
    assert math.isinf(psnr([0, 1], [0, 1]))
    assert psnr([0, 0], [1, 1], data_range=1) == pytest.approx(0.0)


def test_metrics_reject_incompatible_inputs():
    with pytest.raises(MetricError):
        landmark_normalized_error([0, 0], [0], 10)
    with pytest.raises(MetricError):
        temporal_jitter([[0, 0], [1]])
