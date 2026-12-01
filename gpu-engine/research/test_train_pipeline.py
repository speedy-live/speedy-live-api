import pytest
import torch
from torch import nn
from torch.utils.data import DataLoader, TensorDataset

from train import _run_epoch, identity_split
from training_objectives import PairedImageObjective


class Rows:
    def __init__(self, identities):
        self.rows = [{"identity_id": identity} for identity in identities]

    def __len__(self):
        return len(self.rows)


class TwoInputModel(nn.Module):
    def __init__(self):
        super().__init__()
        self.conv = nn.Conv2d(6, 3, kernel_size=1)

    def forward(self, source, identity):
        return self.conv(torch.cat((source, identity), dim=1))


def test_identity_split_keeps_people_disjoint_and_all_rows_accounted_for():
    dataset = Rows(["a", "a", "b", "b", "c", "c", "d", "d"])
    train_indices, validation_indices = identity_split(dataset, 0.25, 7)
    train_ids = {dataset.rows[i]["identity_id"] for i in train_indices}
    validation_ids = {dataset.rows[i]["identity_id"] for i in validation_indices}
    assert train_ids.isdisjoint(validation_ids)
    assert sorted(train_indices + validation_indices) == list(range(len(dataset)))


def test_identity_split_rejects_single_identity():
    with pytest.raises(ValueError, match="At least two distinct identities"):
        identity_split(Rows(["same", "same"]), 0.2, 7)


def test_identity_split_rejects_invalid_fraction():
    with pytest.raises(ValueError, match="between zero and one"):
        identity_split(Rows(["a", "b"]), 1.0, 7)


def test_epoch_runs_training_and_validation_and_returns_finite_metrics():
    source = torch.randn(4, 3, 16, 16)
    identity = torch.randn(4, 3, 16, 16)
    target = torch.randn(4, 3, 16, 16)
    loader = DataLoader(TensorDataset(source, identity, target, torch.arange(4)), batch_size=2)
    model = TwoInputModel()
    objective = PairedImageObjective()
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-3)
    train_metrics = _run_epoch(model, loader, objective, torch.device("cpu"), optimizer)
    validation_metrics = _run_epoch(model, loader, objective, torch.device("cpu"))
    assert set(train_metrics) == {"total", "pixel_l1", "multiscale_l1", "edge_l1"}
    assert all(torch.isfinite(torch.tensor(value)) for value in train_metrics.values())
    assert all(torch.isfinite(torch.tensor(value)) for value in validation_metrics.values())


def test_epoch_rejects_empty_loader():
    model = TwoInputModel()
    with pytest.raises(RuntimeError, match="no examples"):
        _run_epoch(model, [], PairedImageObjective(), torch.device("cpu"))
