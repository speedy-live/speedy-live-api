"""From-scratch five-point facial landmark regressor; random weights until trained."""
from __future__ import annotations

import torch
from torch import nn


class ConvBlock(nn.Module):
    def __init__(self, incoming: int, outgoing: int):
        super().__init__()
        self.layers = nn.Sequential(
            nn.Conv2d(incoming, outgoing, kernel_size=3, stride=2, padding=1, bias=False),
            nn.BatchNorm2d(outgoing),
            nn.SiLU(inplace=True),
            nn.Conv2d(outgoing, outgoing, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(outgoing),
            nn.SiLU(inplace=True),
        )

    def forward(self, value):
        return self.layers(value)


class FaceLandmarkRegressor(nn.Module):
    """Predict normalized [left eye, right eye, nose, left mouth, right mouth] xy."""
    def __init__(self, width: int = 32):
        super().__init__()
        if width < 8 or width > 128:
            raise ValueError("width must be between 8 and 128")
        self.features = nn.Sequential(
            ConvBlock(3, width),
            ConvBlock(width, width * 2),
            ConvBlock(width * 2, width * 4),
            ConvBlock(width * 4, width * 6),
            nn.AdaptiveAvgPool2d(1),
            nn.Flatten(),
        )
        self.regressor = nn.Sequential(
            nn.Linear(width * 6, width * 4),
            nn.SiLU(inplace=True),
            nn.Dropout(0.1),
            nn.Linear(width * 4, 10),
            nn.Sigmoid(),
        )

    def forward(self, image: torch.Tensor) -> torch.Tensor:
        if image.ndim != 4 or image.shape[1] != 3:
            raise ValueError("Input must have shape [batch, 3, height, width].")
        if image.shape[-2] < 64 or image.shape[-1] < 64:
            raise ValueError("Input image dimensions must be at least 64 pixels.")
        return self.regressor(self.features(image))
