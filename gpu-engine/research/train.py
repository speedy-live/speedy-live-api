"""Minimal supervised research trainer; never used by production inference."""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path

import torch
from PIL import Image
from torch import nn
from torch.utils.data import DataLoader, Subset
from torchvision import transforms

from paired_dataset import PairedIdentityDataset
from provenance import verify_registry
from conditional_generator import ConditionalImageGenerator


def identity_split(dataset, validation_fraction: float, seed: int):
    identities = sorted({row["identity_id"] for row in dataset.rows})
    if len(identities) < 2:
        raise ValueError("At least two distinct identities are required for an identity-disjoint split.")
    random.Random(seed).shuffle(identities)
    count = max(1, min(len(identities) - 1, round(len(identities) * validation_fraction)))
    validation_ids = set(identities[:count])
    train_ids = set(identities[count:])
    train_indices = [i for i, row in enumerate(dataset.rows) if row["identity_id"] in train_ids]
    validation_indices = [i for i, row in enumerate(dataset.rows) if row["identity_id"] in validation_ids]
    if not train_indices or not validation_indices:
        raise ValueError("Unable to create non-empty identity-disjoint splits.")
    return train_indices, validation_indices


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--provenance", required=True, help="Signed data-steward consent/license registry JSON")
    parser.add_argument("--output", required=True)
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--learning-rate", type=float, default=1e-4)
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args()
    if args.epochs < 1 or args.batch_size < 1 or args.learning_rate <= 0:
        parser.error("epochs, batch-size and learning-rate must be positive")

    torch.manual_seed(args.seed)
    random.seed(args.seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(args.seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    transform = transforms.Compose([
        transforms.Resize((256, 256)),
        transforms.ToTensor(),
        transforms.Normalize((0.5, 0.5, 0.5), (0.5, 0.5, 0.5)),
    ])
    dataset = PairedIdentityDataset(args.root, args.manifest, transform)
    # Training is blocked unless every row has signed, active, identity-matched
    # training consent and a current commercially approved license record.
    verify_registry(args.provenance, dataset.rows)
    train_indices, validation_indices = identity_split(dataset, 0.2, args.seed)
    loader_generator = torch.Generator().manual_seed(args.seed)
    train_loader = DataLoader(Subset(dataset, train_indices), batch_size=args.batch_size, shuffle=True, generator=loader_generator)
    validation_loader = DataLoader(Subset(dataset, validation_indices), batch_size=args.batch_size)

    model = ConditionalImageGenerator().to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate)
    loss_fn = nn.L1Loss()
    history = []
    for epoch in range(args.epochs):
        model.train()
        train_total = 0.0
        for source, identity, target, _identity_id in train_loader:
            source, identity, target = source.to(device), identity.to(device), target.to(device)
            optimizer.zero_grad(set_to_none=True)
            loss = loss_fn(model(source, identity), target)
            loss.backward()
            optimizer.step()
            train_total += loss.item()
        model.eval()
        validation_total = 0.0
        with torch.no_grad():
            for source, identity, target, _identity_id in validation_loader:
                prediction = model(source.to(device), identity.to(device))
                validation_total += loss_fn(prediction, target.to(device)).item()
        history.append({
            "epoch": epoch + 1,
            "train_l1": train_total / max(1, len(train_loader)),
            "validation_l1": validation_total / max(1, len(validation_loader)),
        })
        print(json.dumps(history[-1]))

    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    checkpoint = {
        "model_state_dict": model.cpu().state_dict(),
        "architecture": "SPEEDY LIVE ConditionalImageGenerator",
        "architecture_version": 1,
        "seed": args.seed,
        "training_config": {
            "epochs": args.epochs,
            "batch_size": args.batch_size,
            "learning_rate": args.learning_rate,
            "validation_fraction": 0.2,
            "device": str(device),
            "torch_version": torch.__version__,
        },
        "split_counts": {"train": len(train_indices), "validation": len(validation_indices)},
        "history": history,
        "dataset_manifest_sha256": hashlib.sha256(Path(args.manifest).read_bytes()).hexdigest(),
        "warning": "Research checkpoint only; not qualified for customer inference.",
    }
    temporary = output.with_suffix(output.suffix + ".tmp")
    torch.save(checkpoint, temporary)
    temporary.replace(output)
    checkpoint_hash = hashlib.sha256(output.read_bytes()).hexdigest()
    metadata = {
        "checkpoint": output.name,
        "checkpoint_sha256": checkpoint_hash,
        "architecture": checkpoint["architecture"],
        "architecture_version": checkpoint["architecture_version"],
        "dataset_manifest_sha256": checkpoint["dataset_manifest_sha256"],
        "training_config": checkpoint["training_config"],
        "split_counts": checkpoint["split_counts"],
        "warning": checkpoint["warning"],
    }
    metadata_path = output.with_suffix(output.suffix + ".json")
    metadata_tmp = metadata_path.with_suffix(metadata_path.suffix + ".tmp")
    metadata_tmp.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    metadata_tmp.replace(metadata_path)
    print(json.dumps({"checkpoint": str(output), "checkpoint_sha256": checkpoint_hash,
                      "metadata": str(metadata_path), "status": "research_only"}))


if __name__ == "__main__":
    main()
