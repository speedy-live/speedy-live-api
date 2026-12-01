"""Deterministic, provenance-gated paired-image research trainer.

Every resulting checkpoint is research-only and must pass independent quality,
identity, safety and performance qualification before production use.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path

import torch
from torch.utils.data import DataLoader, Subset
from torchvision import transforms

from conditional_generator import ConditionalImageGenerator
from paired_dataset import PairedIdentityDataset
from provenance import verify_registry
from training_objectives import PairedImageObjective


def identity_split(dataset, validation_fraction: float, seed: int):
    if not 0 < validation_fraction < 1:
        raise ValueError("validation_fraction must be between zero and one.")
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


def _run_epoch(model, loader, objective, device, optimizer=None):
    training = optimizer is not None
    model.train(training)
    totals = {"total": 0.0, "pixel_l1": 0.0, "multiscale_l1": 0.0, "edge_l1": 0.0}
    examples = 0
    for source, identity, target, _identity_id in loader:
        source, identity, target = source.to(device), identity.to(device), target.to(device)
        if training:
            optimizer.zero_grad(set_to_none=True)
        with torch.set_grad_enabled(training):
            prediction = model(source, identity)
            loss, parts = objective(prediction, target)
            if training:
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
                optimizer.step()
        count = source.shape[0]
        totals["total"] += loss.detach().item() * count
        for name, value in parts.items():
            totals[name] += value.item() * count
        examples += count
    if not examples:
        raise RuntimeError("Training or validation loader produced no examples.")
    return {name: value / examples for name, value in totals.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--provenance", required=True, help="Signed data-steward consent/license registry JSON")
    parser.add_argument("--output", required=True)
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--learning-rate", type=float, default=1e-4)
    parser.add_argument("--validation-fraction", type=float, default=0.2)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--num-workers", type=int, default=0)
    parser.add_argument("--pixel-weight", type=float, default=1.0)
    parser.add_argument("--multiscale-weight", type=float, default=0.5)
    parser.add_argument("--edge-weight", type=float, default=0.25)
    args = parser.parse_args()
    if args.epochs < 1 or args.batch_size < 1 or args.learning_rate <= 0 or args.num_workers < 0:
        parser.error("epochs, batch-size and learning-rate must be positive; num-workers cannot be negative")
    if not 0 < args.validation_fraction < 1:
        parser.error("validation-fraction must be between zero and one")
    if any(weight < 0 for weight in (args.pixel_weight, args.multiscale_weight, args.edge_weight)):
        parser.error("loss weights cannot be negative")
    if not any((args.pixel_weight, args.multiscale_weight, args.edge_weight)):
        parser.error("at least one loss weight must be positive")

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
    train_indices, validation_indices = identity_split(dataset, args.validation_fraction, args.seed)
    loader_generator = torch.Generator().manual_seed(args.seed)
    train_loader = DataLoader(
        Subset(dataset, train_indices), batch_size=args.batch_size, shuffle=True,
        generator=loader_generator, num_workers=args.num_workers,
        pin_memory=device.type == "cuda",
    )
    validation_loader = DataLoader(
        Subset(dataset, validation_indices), batch_size=args.batch_size, shuffle=False,
        num_workers=args.num_workers, pin_memory=device.type == "cuda",
    )

    model = ConditionalImageGenerator().to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate)
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(optimizer, mode="min", factor=0.5, patience=2)
    objective = PairedImageObjective(args.pixel_weight, args.multiscale_weight, args.edge_weight).to(device)
    history = []
    best_validation = float("inf")
    best_state = None
    for epoch in range(args.epochs):
        train_metrics = _run_epoch(model, train_loader, objective, device, optimizer)
        validation_metrics = _run_epoch(model, validation_loader, objective, device)
        scheduler.step(validation_metrics["total"])
        record = {
            "epoch": epoch + 1,
            "learning_rate": optimizer.param_groups[0]["lr"],
            "train": train_metrics,
            "validation": validation_metrics,
        }
        history.append(record)
        print(json.dumps(record))
        if validation_metrics["total"] < best_validation:
            best_validation = validation_metrics["total"]
            best_state = {key: value.detach().cpu().clone() for key, value in model.state_dict().items()}

    if best_state is None:
        raise RuntimeError("Training completed without a valid best checkpoint.")
    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    checkpoint = {
        "model_state_dict": best_state,
        "architecture": "SPEEDY LIVE ConditionalImageGenerator",
        "architecture_version": 1,
        "seed": args.seed,
        "training_config": {
            "epochs": args.epochs,
            "batch_size": args.batch_size,
            "learning_rate": args.learning_rate,
            "validation_fraction": args.validation_fraction,
            "num_workers": args.num_workers,
            "loss_weights": {
                "pixel": args.pixel_weight,
                "multiscale": args.multiscale_weight,
                "edge": args.edge_weight,
            },
            "device": str(device),
            "torch_version": torch.__version__,
        },
        "split_counts": {"train": len(train_indices), "validation": len(validation_indices)},
        "best_validation_total": best_validation,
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
        "best_validation_total": best_validation,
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
