"""Local consent-gated landmark dataset for training the owned face landmark model."""
from __future__ import annotations

import csv
from pathlib import Path

import torch
from PIL import Image, ImageOps
from torch.utils.data import Dataset


LANDMARK_COLUMNS = (
    "left_eye_x", "left_eye_y", "right_eye_x", "right_eye_y",
    "nose_x", "nose_y", "left_mouth_x", "left_mouth_y",
    "right_mouth_x", "right_mouth_y",
)
REQUIRED = ("image_path", "identity_id", "consent_id", "license_id", *LANDMARK_COLUMNS)


class LandmarkDataset(Dataset):
    def __init__(self, root: str | Path, manifest: str | Path, size: int = 256):
        self.root = Path(root).resolve()
        self.manifest = Path(manifest).resolve()
        if self.root not in self.manifest.parents or not self.manifest.is_file():
            raise ValueError("Manifest must be a file inside the dataset root.")
        if size < 64 or size > 1024:
            raise ValueError("size must be between 64 and 1024")
        self.size = size
        with self.manifest.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames or not set(REQUIRED).issubset(reader.fieldnames):
                raise ValueError("Landmark manifest is missing required columns.")
            self.rows = list(reader)
        if not self.rows:
            raise ValueError("Landmark manifest contains no records.")
        for row in self.rows:
            if not row["identity_id"] or not row["consent_id"] or not row["license_id"]:
                raise ValueError("Every image requires identity, consent and license IDs.")
            coordinates = [float(row[column]) for column in LANDMARK_COLUMNS]
            if not all(0.0 <= value <= 1.0 for value in coordinates):
                raise ValueError("Landmark coordinates must be normalized to [0, 1].")

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        row = self.rows[index]
        path = (self.root / row["image_path"]).resolve()
        if self.root not in path.parents or not path.is_file():
            raise ValueError("Image path is missing or escapes the dataset root.")
        with Image.open(path) as opened:
            image = ImageOps.exif_transpose(opened).convert("RGB").resize(
                (self.size, self.size), Image.Resampling.LANCZOS
            )
            pixels = torch.from_numpy(__import__("numpy").array(image)).permute(2, 0, 1).float() / 127.5 - 1.0
        labels = torch.tensor([float(row[column]) for column in LANDMARK_COLUMNS], dtype=torch.float32)
        return pixels, labels, row["identity_id"]
