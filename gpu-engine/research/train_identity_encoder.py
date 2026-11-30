"""Train SPEEDY LIVE's in-house identity encoder on steward-approved local data."""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path

import torch
from torch.utils.data import DataLoader

from identity_dataset import IdentityBalancedBatchSampler, IdentityImageDataset
from identity_encoder import FaceIdentityEncoder, supervised_contrastive_loss
from provenance import verify_registry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--provenance", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--epochs", type=int, default=30)
    parser.add_argument("--learning-rate", type=float, default=0.0003)
    parser.add_argument("--identities-per-batch", type=int, default=8)
    parser.add_argument("--images-per-identity", type=int, default=4)
    parser.add_argument("--embedding-dim", type=int, default=256)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--size", type=int, default=112)
    args = parser.parse_args()
    if args.epochs < 1 or args.learning_rate <= 0:
        parser.error("epochs and learning-rate must be positive")

    random.seed(args.seed)
    torch.manual_seed(args.seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(args.seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    dataset = IdentityImageDataset(args.root, args.manifest, args.size)
    verify_registry(args.provenance, dataset.rows)
    sampler = IdentityBalancedBatchSampler(
        dataset, args.identities_per_batch, args.images_per_identity, args.seed)
    loader = DataLoader(dataset, batch_sampler=sampler)
    model = FaceIdentityEncoder(args.embedding_dim).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate, weight_decay=1e-4)
    history = []

    for epoch in range(args.epochs):
        model.train()
        losses = []
        for images, labels in loader:
            images, labels = images.to(device), labels.to(device)
            optimizer.zero_grad(set_to_none=True)
            loss = supervised_contrastive_loss(model(images), labels)
            loss.backward()
            optimizer.step()
            losses.append(float(loss.detach().cpu()))
        if not losses:
            raise RuntimeError("No identity training batches were produced.")
        record = {"epoch": epoch + 1, "supervised_contrastive_loss": sum(losses) / len(losses)}
        history.append(record)
        print(json.dumps(record))

    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    checkpoint = {
        "state_dict": model.cpu().state_dict(),
        "architecture": "SPEEDY LIVE FaceIdentityEncoder",
        "architecture_version": 1,
        "embedding_dim": args.embedding_dim,
        "input_size": args.size,
        "seed": args.seed,
        "training": {"epochs": args.epochs, "learning_rate": args.learning_rate,
                     "identities_per_batch": args.identities_per_batch,
                     "images_per_identity": args.images_per_identity,
                     "device": str(device), "torch_version": torch.__version__},
        "identity_count": len(dataset.identity_to_label),
        "image_count": len(dataset),
        "manifest_sha256": hashlib.sha256(Path(args.manifest).read_bytes()).hexdigest(),
        "history": history,
        "status": "research_only_not_qualified_for_customer_inference",
    }
    temporary = output.with_suffix(output.suffix + ".tmp")
    torch.save(checkpoint, temporary)
    temporary.replace(output)
    report = {"checkpoint": output.name,
              "checkpoint_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
              "manifest_sha256": checkpoint["manifest_sha256"],
              "architecture": checkpoint["architecture"], "identity_count": checkpoint["identity_count"],
              "image_count": checkpoint["image_count"], "training": checkpoint["training"],
              "status": checkpoint["status"]}
    sidecar = output.with_suffix(output.suffix + ".json")
    temp_sidecar = sidecar.with_suffix(sidecar.suffix + ".tmp")
    temp_sidecar.write_text(json.dumps(report, indent=2), encoding="utf-8")
    temp_sidecar.replace(sidecar)
    print(json.dumps(report))


if __name__ == "__main__":
    main()
