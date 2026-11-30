import pytest
import torch

from identity_encoder import FaceIdentityEncoder, supervised_contrastive_loss


def test_identity_encoder_returns_normalized_embeddings():
    model = FaceIdentityEncoder(embedding_dim=64, width=8).eval()
    with torch.inference_mode():
        embeddings = model(torch.randn(3, 3, 112, 112))
    assert embeddings.shape == (3, 64)
    assert torch.allclose(embeddings.norm(dim=1), torch.ones(3), atol=1e-5)


def test_identity_encoder_rejects_invalid_input():
    model = FaceIdentityEncoder(width=8)
    with pytest.raises(ValueError, match="3"):
        model(torch.randn(1, 1, 112, 112))
    with pytest.raises(ValueError, match="64"):
        model(torch.randn(1, 3, 32, 32))


def test_contrastive_loss_is_finite_and_backpropagates():
    embeddings = torch.randn(8, 32, requires_grad=True)
    labels = torch.tensor([0, 0, 1, 1, 2, 2, 3, 3])
    loss = supervised_contrastive_loss(embeddings, labels)
    assert torch.isfinite(loss)
    loss.backward()
    assert embeddings.grad is not None


def test_contrastive_loss_requires_positive_pairs():
    with pytest.raises(ValueError, match="positive identity pair"):
        supervised_contrastive_loss(torch.randn(3, 16), torch.tensor([0, 1, 2]))
