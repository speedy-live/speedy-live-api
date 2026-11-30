import csv
import pytest
from PIL import Image

from landmark_dataset import LANDMARK_COLUMNS, LandmarkDataset


def create_dataset(root):
    Image.new("RGB", (80, 90), "white").save(root / "face.png")
    fields = ["image_path", "identity_id", "consent_id", "license_id", *LANDMARK_COLUMNS]
    row = {"image_path": "face.png", "identity_id": "id-1", "consent_id": "c-1", "license_id": "l-1"}
    for i, column in enumerate(LANDMARK_COLUMNS):
        row[column] = str(0.2 + i * 0.05)
    with (root / "manifest.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerow(row)


def test_loads_normalized_landmark_training_record(tmp_path):
    create_dataset(tmp_path)
    dataset = LandmarkDataset(tmp_path, tmp_path / "manifest.csv", size=64)
    image, labels, identity = dataset[0]
    assert tuple(image.shape) == (3, 64, 64)
    assert tuple(labels.shape) == (10,)
    assert identity == "id-1"


def test_rejects_coordinates_outside_normalized_range(tmp_path):
    create_dataset(tmp_path)
    text = (tmp_path / "manifest.csv").read_text().replace("0.2", "1.2", 1)
    (tmp_path / "manifest.csv").write_text(text)
    with pytest.raises(ValueError, match="normalized"):
        LandmarkDataset(tmp_path, tmp_path / "manifest.csv")
