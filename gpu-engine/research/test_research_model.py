import pytest
import torch

from conditional_generator import ConditionalImageGenerator


def test_generator_returns_rgb_candidate_at_input_resolution():
    model = ConditionalImageGenerator(base_channels=8).eval()
    source = torch.zeros(1, 3, 64, 64)
    identity = torch.zeros(1, 3, 64, 64)
    with torch.no_grad():
        output = model(source, identity)
    assert output.shape == (1, 3, 64, 64)
    assert torch.isfinite(output).all()


def test_generator_rejects_mismatched_inputs():
    model = ConditionalImageGenerator(base_channels=8)
    with pytest.raises(ValueError, match="matching"):
        model(torch.zeros(1, 3, 64, 64), torch.zeros(1, 3, 32, 32))


def test_generator_rejects_dimensions_not_divisible_by_16():
    model = ConditionalImageGenerator(base_channels=8)
    with pytest.raises(ValueError, match="divisible by 16"):
        model(torch.zeros(1, 3, 63, 64), torch.zeros(1, 3, 63, 64))
