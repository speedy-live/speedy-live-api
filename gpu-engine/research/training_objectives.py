"""Differentiable reconstruction losses for paired-image research training.

These losses improve structural supervision but do not establish identity fidelity
or production quality. All inputs are RGB NCHW tensors in the same normalized range.
"""
from __future__ import annotations

import torch
import torch.nn.functional as F
from torch import nn


class PairedImageObjective(nn.Module):
    """Combine pixel, multi-scale and Sobel-edge reconstruction supervision."""

    def __init__(self, pixel_weight: float = 1.0, multiscale_weight: float = 0.5,
                 edge_weight: float = 0.25):
        super().__init__()
        weights = (pixel_weight, multiscale_weight, edge_weight)
        if any(not isinstance(value, (int, float)) or value < 0 for value in weights):
            raise ValueError("Loss weights must be non-negative numbers.")
        if not any(weights):
            raise ValueError("At least one loss weight must be positive.")
        self.pixel_weight = float(pixel_weight)
        self.multiscale_weight = float(multiscale_weight)
        self.edge_weight = float(edge_weight)
        horizontal = torch.tensor([[-1., 0., 1.], [-2., 0., 2.], [-1., 0., 1.]]) / 8
        vertical = horizontal.t().contiguous()
        self.register_buffer("sobel_x", horizontal.view(1, 1, 3, 3))
        self.register_buffer("sobel_y", vertical.view(1, 1, 3, 3))

    @staticmethod
    def _validate(prediction: torch.Tensor, target: torch.Tensor) -> None:
        if prediction.shape != target.shape or prediction.ndim != 4:
            raise ValueError("Prediction and target must have matching NCHW shapes.")
        if prediction.shape[1] != 3 or min(prediction.shape[-2:]) < 4:
            raise ValueError("Inputs must be RGB images at least 4x4 pixels.")
        if not torch.is_floating_point(prediction) or not torch.is_floating_point(target):
            raise ValueError("Prediction and target must be floating-point tensors.")
        if not torch.isfinite(prediction).all() or not torch.isfinite(target).all():
            raise ValueError("Prediction and target must contain only finite values.")

    def forward(self, prediction: torch.Tensor, target: torch.Tensor):
        self._validate(prediction, target)
        pixel = F.l1_loss(prediction, target)
        multi = prediction.new_zeros(())
        predicted_scale, target_scale = prediction, target
        levels = 0
        for _ in range(3):
            if min(predicted_scale.shape[-2:]) < 4:
                break
            multi = multi + F.l1_loss(predicted_scale, target_scale)
            levels += 1
            if min(predicted_scale.shape[-2:]) < 8:
                break
            predicted_scale = F.avg_pool2d(predicted_scale, 2, 2)
            target_scale = F.avg_pool2d(target_scale, 2, 2)
        multi = multi / max(1, levels)
        channels = prediction.shape[1]
        sx = self.sobel_x.to(dtype=prediction.dtype).expand(channels, 1, 3, 3)
        sy = self.sobel_y.to(dtype=prediction.dtype).expand(channels, 1, 3, 3)
        pred_x = F.conv2d(prediction, sx, padding=1, groups=channels)
        pred_y = F.conv2d(prediction, sy, padding=1, groups=channels)
        target_x = F.conv2d(target, sx, padding=1, groups=channels)
        target_y = F.conv2d(target, sy, padding=1, groups=channels)
        edge = F.l1_loss(pred_x, target_x) + F.l1_loss(pred_y, target_y)
        total = self.pixel_weight * pixel + self.multiscale_weight * multi + self.edge_weight * edge
        return total, {"pixel_l1": pixel.detach(), "multiscale_l1": multi.detach(),
                       "edge_l1": edge.detach()}
