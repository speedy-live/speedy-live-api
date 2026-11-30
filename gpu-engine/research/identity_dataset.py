"""Consent-gated local face identity dataset with identity-balanced batch sampling."""
from __future__ import annotations

import csv
import random
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageOps
from torch.utils.data import Dataset, Sampler


REQUIRED = ("image_path", "identity_id", "consent_id", "license_id")


class IdentityImageDataset(Dataset):
    def __init__(self, root, manifest, size=112):
        self.root = Path(root).resolve()
        manifest_path = Path(manifest).resolve()
        if self.root not in manifest_path.parents or not manifest_path.is_file():
            raise ValueError("Manifest must be a file inside the dataset root.")
        if size < 64 or size > 512:
            raise ValueError("size must be between 64 and 512")
        self.size = size
        with manifest_path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames or not set(REQUIRED).issubset(reader.fieldnames):
                raise ValueError("Identity manifest is missing required columns.")
            self.rows = list(reader)
        if not self.rows:
            raise ValueError("Identity manifest contains no records.")
        self.identity_to_label = {identity: index for index, identity in enumerate(
            sorted({row["identity_id"] for row in self.rows if row["identity_id"]}))}
        if len(self.identity_to_label) < 2:
            raise ValueError("At least two distinct identities are required.")
        self.labels = []
        for row in self.rows:
            if not all(row.get(key) for key in REQUIRED):
                raise ValueError("Every image requires identity, consent and license IDs.")
            self.labels.append(self.identity_to_label[row["identity_id"]])
        self.by_identity = defaultdict(list)
        for index, label in enumerate(self.labels):
            self.by_identity[label].append(index)

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        row = self.rows[index]
        path = (self.root / row["image_path"]).resolve()
        if self.root not in path.parents or not path.is_file():
            raise ValueError("Image path is missing or escapes the dataset root.")
        with Image.open(path) as opened:
            image = ImageOps.exif_transpose(opened).convert("RGB").resize(
                (self.size, self.size), Image.Resampling.LANCZOS)
            tensor = torch.from_numpy(np.array(image)).permute(2, 0, 1).float() / 127.5 - 1.0
        return tensor, self.labels[index]


class IdentityBalancedBatchSampler(Sampler[list[int]]):
    """P identities x K images, guaranteeing positive pairs in every batch."""
    def __init__(self, dataset: IdentityImageDataset, identities_per_batch=8,
                 images_per_identity=4, seed=2026):
        self.dataset = dataset
        self.p = identities_per_batch
        self.k = images_per_identity
        self.seed = seed
        eligible = {label: indices for label, indices in dataset.by_identity.items()
                    if len(indices) >= 2}
        if len(eligible) < 2 or self.p < 2 or self.k < 2:
            raise ValueError("Need at least two identities with two images each; P and K must be >= 2.")
        self.eligible = eligible
        self.batches = max(1, len(dataset) // (self.p * self.k))

    def __len__(self):
        return self.batches

    def __iter__(self):
        rng = random.Random(self.seed)
        labels = list(self.eligible)
        for _ in range(self.batches):
            chosen = rng.sample(labels, min(self.p, len(labels)))
            batch = []
            for label in chosen:
                members = self.eligible[label]
                batch.extend(rng.choices(members, k=self.k))
            yield batch
