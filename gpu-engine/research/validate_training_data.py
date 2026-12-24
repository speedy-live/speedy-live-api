"""Preflight private datasets before any expensive GPU training begins.

Only aggregate counts are printed. Image paths, identities, consent IDs and
license IDs are never emitted.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
from collections import Counter
from pathlib import Path

import json
import torch
from torchvision import transforms

from paired_dataset import PairedIdentityDataset
from identity_dataset import IdentityImageDataset, IdentityBalancedBatchSampler
from landmark_dataset import LandmarkDataset
from provenance import verify_registry


def verify_optional_hashes(dataset, path_fields, root: Path) -> int:
    checked = 0
    for row in dataset.rows:
        for field in path_fields:
            hash_field = field.replace("_path", "_sha256")
            expected = row.get(hash_field)
            if expected:
                path = (root / row[field]).resolve()
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                if not hmac.compare_digest(digest, expected.lower()):
                    raise ValueError("A prepared paired-image file failed its SHA-256 check.")
                checked += 1
    return checked


def check_images(dataset, kind: str) -> None:
    # Decode every image before training so corrupt or unsupported files fail
    # during the cheap preflight stage, not after a rented GPU is running.
    for index in range(len(dataset)):
        try:
            dataset[index]
        except Exception as exc:
            raise ValueError(f"{kind} dataset contains an unreadable or invalid sample.") from exc


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("paired-root", "paired-manifest", "identity-root",
                 "identity-manifest", "landmark-root", "landmark-manifest",
                 "provenance"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()

    paired_root = Path(args.paired_root).resolve()
    identity_root = Path(args.identity_root).resolve()
    landmark_root = Path(args.landmark_root).resolve()

    paired = PairedIdentityDataset(
        paired_root, args.paired_manifest,
        transforms.Compose([
            transforms.Resize((256, 256)), transforms.ToTensor(),
            transforms.Normalize((0.5, 0.5, 0.5), (0.5, 0.5, 0.5)),
        ]),
    )
    identities = IdentityImageDataset(identity_root, args.identity_manifest)
    landmarks = LandmarkDataset(landmark_root, args.landmark_manifest)

    # Validate every consent/license reference before any training process starts.
    verify_registry(args.provenance, paired.rows)
    verify_registry(args.provenance, identities.rows)
    verify_registry(args.provenance, landmarks.rows)

    paired_counts = Counter(row["identity_id"] for row in paired.rows)
    landmark_counts = Counter(row["identity_id"] for row in landmarks.rows)
    if len(paired_counts) < 2:
        raise ValueError("Paired dataset needs at least two distinct identities.")
    if len(landmark_counts) < 2:
        raise ValueError("Landmark dataset needs at least two distinct identities.")
    if any(count < 2 for count in identities.by_identity.values()):
        raise ValueError("Every identity encoder identity needs at least two images.")
    # Constructing the sampler checks that at least two identities can form
    # positive pairs for supervised contrastive learning.
    sampler = IdentityBalancedBatchSampler(identities)

    check_images(paired, "paired-image")
    check_images(identities, "identity")
    check_images(landmarks, "landmark")
    hash_count = verify_optional_hashes(
        paired, ("source_path", "identity_path", "target_path"), paired_root
    )

    report = {
        "status": "preflight_passed",
        "paired_examples": len(paired),
        "paired_identity_count": len(paired_counts),
        "identity_images": len(identities),
        "identity_count": len(identities.identity_to_label),
        "identity_batches_per_epoch": len(sampler),
        "landmark_examples": len(landmarks),
        "landmark_identity_count": len(landmark_counts),
        "paired_file_hashes_verified": hash_count,
        "image_decode_checks": len(paired) * 3 + len(identities) + len(landmarks),
        "cuda_available": torch.cuda.is_available(),
        "note": "Aggregate metadata only; no personal image or identity data printed.",
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
