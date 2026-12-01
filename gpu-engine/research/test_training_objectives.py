import pytest
import torch

from training_objectives import PairedImageObjective


def test_objective_returns_finite_components_and_backpropagates():
    prediction = torch.randn(2, 3, 64, 64, requires_grad=True)
    target = torch.randn(2, 3, 64, 64)
    loss, parts = PairedImageObjective()(prediction, target)
    assert torch.isfinite(loss)
    assert set(parts) == {"pixel_l1", "multiscale_l1", "edge_l1"}
    loss.backward()
    assert prediction.grad is not None
    assert torch.isfinite(prediction.grad).all()


def test_objective_is_zero_for_identical_images():
    image = torch.randn(1, 3, 32, 32)
    loss, _ = PairedImageObjective()(image, image)
    assert loss.item() == pytest.approx(0.0, abs=1e-7)


def test_objective_rejects_mismatched_shapes():
    with pytest.raises(ValueError, match="matching NCHW"):
        PairedImageObjective()(torch.zeros(1, 3, 16, 16), torch.zeros(1, 3, 32, 32))


def test_objective_rejects_non_finite_values():
    image = torch.zeros(1, 3, 16, 16)
    image[0, 0, 0, 0] = float("nan")
    with pytest.raises(ValueError, match="finite"):
        PairedImageObjective()(image, torch.zeros_like(image))


def test_objective_requires_nonzero_weight():
    with pytest.raises(ValueError, match="positive"):
        PairedImageObjective(0, 0, 0)
