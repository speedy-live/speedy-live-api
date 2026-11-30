import csv
import pytest
from PIL import Image

from identity_dataset import IdentityBalancedBatchSampler, IdentityImageDataset


def make_data(root):
    rows = []
    for identity in ("person-a", "person-b"):
        for number in range(2):
            name = f"{identity}-{number}.png"
            Image.new("RGB", (80, 80), (number * 30, 100, 150)).save(root / name)
            rows.append({"image_path": name, "identity_id": identity,
                         "consent_id": f"consent-{identity}", "license_id": f"license-{identity}"})
    with (root / "manifest.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def test_identity_dataset_and_balanced_batches(tmp_path):
    make_data(tmp_path)
    dataset = IdentityImageDataset(tmp_path, tmp_path / "manifest.csv", size=64)
    image, label = dataset[0]
    assert tuple(image.shape) == (3, 64, 64)
    sampler = IdentityBalancedBatchSampler(dataset, identities_per_batch=2, images_per_identity=2)
    batch = next(iter(sampler))
    assert len(batch) == 4
    assert len({dataset.labels[index] for index in batch}) == 2


def test_identity_dataset_requires_multiple_identities(tmp_path):
    Image.new("RGB", (80, 80)).save(tmp_path / "one.png")
    with (tmp_path / "manifest.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["image_path", "identity_id", "consent_id", "license_id"])
        writer.writeheader()
        writer.writerow({"image_path": "one.png", "identity_id": "only", "consent_id": "c", "license_id": "l"})
    with pytest.raises(ValueError, match="two distinct identities"):
        IdentityImageDataset(tmp_path, tmp_path / "manifest.csv")


def test_identity_dataset_rejects_missing_provenance_fields(tmp_path):
    Image.new("RGB", (80, 80)).save(tmp_path / "one.png")
    with (tmp_path / "manifest.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["image_path", "identity_id", "consent_id", "license_id"])
        writer.writeheader()
        writer.writerow({"image_path": "one.png", "identity_id": "", "consent_id": "c", "license_id": "l"})
    with pytest.raises(ValueError, match="identity, consent and license"):
        IdentityImageDataset(tmp_path, tmp_path / "manifest.csv")
