import csv

import pytest
from PIL import Image
from torchvision import transforms

from paired_dataset import DatasetManifestError, PairedIdentityDataset


FIELDS = [
    "source_path", "identity_path", "target_path",
    "identity_id", "consent_id", "license_id",
]


def make_image(path):
    Image.new("RGB", (32, 32), "white").save(path)


def test_dataset_loads_only_complete_provenance_rows(tmp_path):
    for name in ("source.png", "identity.png", "target.png"):
        make_image(tmp_path / name)
    manifest = tmp_path / "manifest.csv"
    with manifest.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerow({
            "source_path": "source.png",
            "identity_path": "identity.png",
            "target_path": "target.png",
            "identity_id": "person-001",
            "consent_id": "consent-record-001",
            "license_id": "license-record-001",
        })
    dataset = PairedIdentityDataset(tmp_path, manifest, transforms.ToTensor())
    source, identity, target, identity_id = dataset[0]
    assert source.shape == identity.shape == target.shape == (3, 32, 32)
    assert identity_id == "person-001"


def test_dataset_rejects_path_traversal(tmp_path):
    outside = tmp_path.parent / "outside.png"
    make_image(outside)
    manifest = tmp_path / "manifest.csv"
    with manifest.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerow({
            "source_path": "../outside.png",
            "identity_path": "../outside.png",
            "target_path": "../outside.png",
            "identity_id": "person-001",
            "consent_id": "consent-record-001",
            "license_id": "license-record-001",
        })
    with pytest.raises(DatasetManifestError, match="escapes"):
        PairedIdentityDataset(tmp_path, manifest, transforms.ToTensor())
