"""Train the owned five-point landmark model on steward-approved local annotations."""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path

import torch
from torch import nn
from torch.utils.data import DataLoader, Subset

from face_landmark_model import FaceLandmarkRegressor
from landmark_dataset import LandmarkDataset
from provenance import verify_registry


def split_by_identity(dataset, fraction: float, seed: int):
    identities = sorted({row["identity_id"] for row in dataset.rows})
    if len(identities) < 2:
        raise ValueError("At least two identities are required for an identity-disjoint split.")
    random.Random(seed).shuffle(identities)
    count = max(1, min(len(identities) - 1, round(len(identities) * fraction)))
    validation_ids = set(identities[:count])
    train = [i for i, row in enumerate(dataset.rows) if row["identity_id"] not in validation_ids]
    validation = [i for i, row in enumerate(dataset.rows) if row["identity_id"] in validation_ids]
    if not train or not validation:
        raise ValueError("Could not create non-empty identity-disjoint splits.")
    return train, validation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--provenance", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--epochs", type=int, default=30)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--learning-rate", type=float, default=0.0005)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--size", type=int, default=256)
    args = parser.parse_args()
    if args.epochs < 1 or args.batch_size < 1 or args.learning_rate <= 0:
        parser.error("epochs, batch-size and learning-rate must be positive")

    random.seed(args.seed)
    torch.manual_seed(args.seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(args.seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    dataset = LandmarkDataset(args.root, args.manifest, args.size)
    verify_registry(args.provenance, dataset.rows)
    train_indices, validation_indices = split_by_identity(dataset, 0.2, args.seed)
    generator = torch.Generator().manual_seed(args.seed)
    train_loader = DataLoader(Subset(dataset, train_indices), batch_size=args.batch_size,
                              shuffle=True, generator=generator)
    validation_loader = DataLoader(Subset(dataset, validation_indices), batch_size=args.batch_size)
    model = FaceLandmarkRegressor().to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate)
    loss_fn = nn.SmoothL1Loss()
    history = []

    for epoch in range(args.epochs):
        model.train()
        train_losses = []
        for images, targets, _identity in train_loader:
            images, targets = images.to(device), targets.to(device)
            optimizer.zero_grad(set_to_none=True)
            loss = loss_fn(model(images), targets)
            loss.backward()
            optimizer.step()
            train_losses.append(float(loss.detach().cpu()))
        model.eval()
        validation_losses = []
        with torch.inference_mode():
            for images, targets, _identity in validation_loader:
                validation_losses.append(float(loss_fn(model(images.to(device)), targets.to(device)).cpu()))
        record = {"epoch": epoch + 1, "train_smooth_l1": sum(train_losses) / len(train_losses),
                  "validation_smooth_l1": sum(validation_losses) / len(validation_losses)}
        history.append(record)
        print(json.dumps(record))

    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    checkpoint = {
        "state_dict": model.cpu().state_dict(),
        "architecture": "SPEEDY LIVE FaceLandmarkRegressor",
        "architecture_version": 1,
        "input_size": args.size,
        "landmark_order": ["left_eye", "right_eye", "nose", "left_mouth", "right_mouth"],
        "seed": args.seed,
        "training": {"epochs": args.epochs, "batch_size": args.batch_size,
                     "learning_rate": args.learning_rate, "device": str(device),
                     "torch_version": torch.__version__},
        "identity_split_counts": {"train": len(train_indices), "validation": len(validation_indices)},
        "manifest_sha256": hashlib.sha256(Path(args.manifest).read_bytes()).hexdigest(),
        "history": history,
        "status": "research_only_not_qualified_for_customer_inference",
    }
    temporary = output.with_suffix(output.suffix + ".tmp")
    torch.save(checkpoint, temporary)
    temporary.replace(output)
    report = {"checkpoint": output.name, "checkpoint_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
              "manifest_sha256": checkpoint["manifest_sha256"], "architecture": checkpoint["architecture"],
              "training": checkpoint["training"], "identity_split_counts": checkpoint["identity_split_counts"],
              "status": checkpoint["status"]}
    sidecar = output.with_suffix(output.suffix + ".json")
    temp_sidecar = sidecar.with_suffix(sidecar.suffix + ".tmp")
    temp_sidecar.write_text(json.dumps(report, indent=2), encoding="utf-8")
    temp_sidecar.replace(sidecar)
    print(json.dumps(report))


if __name__ == "__main__":
    main()
