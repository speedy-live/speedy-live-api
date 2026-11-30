import csv
import json

import pytest
from PIL import Image

from prepare_dataset import prepare


def write_inputs(root):
    for name in ("source.png", "identity.png", "target.png"):
        Image.new("RGB", (100, 100), "white").save(root / name)
    fields = ["source_path", "identity_path", "target_path", "identity_id", "consent_id", "license_id"]
    manifest = root / "manifest.csv"
    with manifest.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerow({
            "source_path": "source.png", "identity_path": "identity.png",
            "target_path": "target.png", "identity_id": "pseudonymous-1",
            "consent_id": "consent-1", "license_id": "license-1",
        })
    landmarks = {
        name: {
            "left_eye": [30, 35], "right_eye": [70, 35], "nose": [50, 55],
            "left_mouth": [38, 75], "right_mouth": [62, 75],
        } for name in ("source.png", "identity.png", "target.png")
    }
    landmark_file = root / "landmarks.json"
    landmark_file.write_text(json.dumps(landmarks), encoding="utf-8")
    return manifest, landmark_file


def test_prepares_aligned_triplet_and_hash_manifest(tmp_path):
    root = tmp_path / "input"
    root.mkdir()
    manifest, landmarks = write_inputs(root)
    output = tmp_path / "prepared"
    result = prepare(root, manifest, landmarks, output, 128)
    with result.open(newline="", encoding="utf-8") as handle:
        row = next(csv.DictReader(handle))
    for key in ("source_path", "identity_path", "target_path"):
        assert (output / row[key]).is_file()
        assert len(row[key.replace("_path", "_sha256")]) == 64
        with Image.open(output / row[key]) as image:
            assert image.size == (128, 128)
    assert row["identity_id"] == "pseudonymous-1"


def test_requires_landmarks_for_each_image(tmp_path):
    root = tmp_path / "input"
    root.mkdir()
    manifest, landmarks = write_inputs(root)
    data = json.loads(landmarks.read_text())
    data.pop("target.png")
    landmarks.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="Missing approved landmarks"):
        prepare(root, manifest, landmarks, tmp_path / "prepared")


def test_refuses_overlapping_input_and_output_roots(tmp_path):
    root = tmp_path / "input"
    root.mkdir()
    manifest, landmarks = write_inputs(root)
    with pytest.raises(ValueError, match="separate and non-overlapping"):
        prepare(root, manifest, landmarks, root / "prepared")
