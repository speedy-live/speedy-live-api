"""In-house identity embedding network; untrained weights are not useful for matching."""
from __future__ import annotations

import torch
import torch.nn.functional as F
from torch import nn


class IdentityBlock(nn.Module):
    def __init__(self, incoming: int, outgoing: int, stride: int):
        super().__init__()
        self.layers = nn.Sequential(
            nn.Conv2d(incoming, outgoing, 3, stride=stride, padding=1, bias=False),
            nn.BatchNorm2d(outgoing),
            nn.PReLU(outgoing),
            nn.Conv2d(outgoing, outgoing, 3, padding=1, groups=outgoing, bias=False),
            nn.Conv2d(outgoing, outgoing, 1, bias=False),
            nn.BatchNorm2d(outgoing),
            nn.PReLU(outgoing),
        )
        self.skip = (nn.Identity() if incoming == outgoing and stride == 1 else
                     nn.Sequential(nn.Conv2d(incoming, outgoing, 1, stride=stride, bias=False),
                                   nn.BatchNorm2d(outgoing)))

    def forward(self, value):
        return self.layers(value) + self.skip(value)


class FaceIdentityEncoder(nn.Module):
    """Produces L2-normalized embeddings for consented identity research."""
    def __init__(self, embedding_dim: int = 256, width: int = 32):
        super().__init__()
        if embedding_dim < 32 or embedding_dim > 1024:
            raise ValueError("embedding_dim must be between 32 and 1024")
        if width < 8 or width > 128:
            raise ValueError("width must be between 8 and 128")
        self.stem = nn.Sequential(nn.Conv2d(3, width, 3, 2, 1, bias=False),
                                  nn.BatchNorm2d(width), nn.PReLU(width))
        self.backbone = nn.Sequential(
            IdentityBlock(width, width, 1),
            IdentityBlock(width, width * 2, 2),
            IdentityBlock(width * 2, width * 2, 1),
            IdentityBlock(width * 2, width * 4, 2),
            IdentityBlock(width * 4, width * 4, 1),
            IdentityBlock(width * 4, width * 6, 2),
            IdentityBlock(width * 6, width * 6, 1),
        )
        self.pool = nn.AdaptiveAvgPool2d(1)
        self.projection = nn.Linear(width * 6, embedding_dim, bias=False)
        self.embedding_norm = nn.BatchNorm1d(embedding_dim)

    def forward(self, images: torch.Tensor) -> torch.Tensor:
        if images.ndim != 4 or images.shape[1] != 3:
            raise ValueError("Input must have shape [batch, 3, height, width].")
        if images.shape[-2] < 64 or images.shape[-1] < 64:
            raise ValueError("Input image dimensions must be at least 64 pixels.")
        features = self.pool(self.backbone(self.stem(images))).flatten(1)
        return F.normalize(self.embedding_norm(self.projection(features)), p=2, dim=1)


def supervised_contrastive_loss(embeddings: torch.Tensor, labels: torch.Tensor,
                                temperature: float = 0.07) -> torch.Tensor:
    """Supervised contrastive objective; each batch must contain positive pairs."""
    if embeddings.ndim != 2 or labels.ndim != 1 or embeddings.shape[0] != labels.shape[0]:
        raise ValueError("Embeddings and labels must have matching batch dimensions.")
    if embeddings.shape[0] < 2 or temperature <= 0:
        raise ValueError("At least two samples and a positive temperature are required.")
    embeddings = F.normalize(embeddings, dim=1)
    logits = embeddings @ embeddings.T / temperature
    logits = logits - logits.max(dim=1, keepdim=True).values.detach()
    mask = labels[:, None].eq(labels[None, :])
    diagonal = torch.eye(len(labels), dtype=torch.bool, device=labels.device)
    positives = mask & ~diagonal
    valid = positives.any(dim=1)
    if not bool(valid.any()):
        raise ValueError("Each training batch must contain at least one positive identity pair.")
    logits_mask = ~diagonal
    exp_logits = torch.exp(logits) * logits_mask
    log_prob = logits - torch.log(exp_logits.sum(dim=1, keepdim=True).clamp_min(1e-12))
    mean_positive = (log_prob * positives).sum(dim=1) / positives.sum(dim=1).clamp_min(1)
    return -mean_positive[valid].mean()
