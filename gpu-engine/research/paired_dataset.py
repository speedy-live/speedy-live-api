"""Consent- and provenance-gated paired image dataset loader."""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Callable

from PIL import Image
from torch.utils.data import Dataset


REQUIRED_COLUMNS = {
    "source_path", "identity_path", "target_path",
    "identity_id", "consent_id", "license_id",
}


class DatasetManifestError(ValueError):
    pass


def _safe_file(root: Path, relative: str) -> Path:
    candidate = (root / relative).resolve()
    if root.resolve() not in candidate.parents:
        raise DatasetManifestError("Dataset path escapes the configured root.")
    if not candidate.is_file():
        raise DatasetManifestError(f"Dataset file is missing: {relative}")
    return candidate


class PairedIdentityDataset(Dataset):
    """Rows must represent consented source/reference/target training triplets.

    The manifest is an auditable index, not proof that consent or licenses are
    valid. The dataset owner must verify those records before training.
    """

    def __init__(self, root: str | Path, manifest: str | Path, transform: Callable):
        self.root = Path(root).resolve()
        manifest_path = Path(manifest).resolve()
        self.transform = transform
        if not manifest_path.is_file():
            raise DatasetManifestError("Manifest file does not exist.")
        if self.root not in manifest_path.parents:
            raise DatasetManifestError("Manifest must be stored inside the dataset root.")
        with manifest_path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames or not REQUIRED_COLUMNS.issubset(reader.fieldnames):
                raise DatasetManifestError("Manifest is missing required provenance columns.")
            self.rows = list(reader)
        if not self.rows:
            raise DatasetManifestError("Manifest contains no training examples.")
        for row in self.rows:
            if not all((row.get(key) or "").strip() for key in REQUIRED_COLUMNS):
                raise DatasetManifestError("Every row requires identity, consent and license references.")
            for key in ("source_path", "identity_path", "target_path"):
                _safe_file(self.root, row[key])

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        row = self.rows[index]
        images = []
        for key in ("source_path", "identity_path", "target_path"):
            path = _safe_file(self.root, row[key])
            try:
                with Image.open(path) as image:
                    images.append(self.transform(image.convert("RGB")))
            except Exception as exc:
                raise DatasetManifestError(f"Invalid training image: {row[key]}") from exc
        return (*images, row["identity_id"])
