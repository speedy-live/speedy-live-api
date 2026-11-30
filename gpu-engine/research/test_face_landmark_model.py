import pytest
import torch

from face_landmark_model import FaceLandmarkRegressor


def test_landmark_model_outputs_five_normalized_xy_points():
    model = FaceLandmarkRegressor(width=8).eval()
    with torch.inference_mode():
        output = model(torch.zeros(2, 3, 128, 128))
    assert output.shape == (2, 10)
    assert torch.all(output >= 0)
    assert torch.all(output <= 1)


def test_landmark_model_rejects_non_rgb_and_small_inputs():
    model = FaceLandmarkRegressor(width=8)
    with pytest.raises(ValueError, match="3"):
        model(torch.zeros(1, 1, 128, 128))
    with pytest.raises(ValueError, match="at least 64"):
        model(torch.zeros(1, 3, 32, 32))
