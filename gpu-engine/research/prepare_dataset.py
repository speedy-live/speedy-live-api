"""Local paired-image preprocessing with explicit landmark inputs.

The tool never detects faces, downloads weights, or contacts external services.
A separately approved local landmark detector/data steward must provide the
landmark JSON. Input and output roots are explicit and output is never written
into the source dataset.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

from PIL import Image

from geometry_pipeline import FaceLandmarks, GeometryError, align_face, normalize_image


FIELDS = ("source_path", "identity_path", "target_path", "identity_id", "consent_id", "license_id")


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def resolve_inside(root: Path, relative: str) -> Path:
    path = (root / relative).resolve()
    if root.resolve() not in path.parents or not path.is_file():
        raise ValueError(f"Missing or unsafe dataset path: {relative}")
    return path


def prepare(root: Path, manifest: Path, landmarks_file: Path, output: Path, size: int = 256) -> Path:
    root, output = root.resolve(), output.resolve()
    if root == output or root in output.parents or output in root.parents:
        raise ValueError("Input and output dataset roots must be separate and non-overlapping.")
    if output.exists() and any(output.iterdir()):
        raise ValueError("Output directory must be new or empty.")
    manifest = manifest.resolve()
    if root not in manifest.parents:
        raise ValueError("Manifest must be inside the input dataset root.")
    landmarks_file = landmarks_file.resolve()
    if not landmarks_file.is_file():
        raise ValueError("Landmark JSON file does not exist.")
    data = json.loads(landmarks_file.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Landmark JSON must be an object keyed by source image path.")

    with manifest.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not set(FIELDS).issubset(reader.fieldnames):
            raise ValueError("Input manifest is missing required columns.")
        rows = list(reader)
    if not rows:
        raise ValueError("Input manifest contains no rows.")

    output.mkdir(parents=True, exist_ok=True)
    prepared = []
    for index, row in enumerate(rows):
        item = {"identity_id": row["identity_id"], "consent_id": row["consent_id"], "license_id": row["license_id"]}
        for field in ("source_path", "identity_path", "target_path"):
            relative = row[field]
            source_path = resolve_inside(root, relative)
            landmark_values = data.get(relative)
            if not isinstance(landmark_values, dict):
                raise ValueError(f"Missing approved landmarks for {relative}")
            with Image.open(source_path) as opened:
                image = normalize_image(opened)
            landmarks = FaceLandmarks.from_mapping(landmark_values, image.width, image.height)
            crop = align_face(image, landmarks, size)
            name = f"{index:08d}_{field.removesuffix('_path')}.png"
            destination = output / name
            crop.save(destination, format="PNG", optimize=True)
            item[field] = name
            item[field.replace("_path", "_sha256")] = digest(destination)
        prepared.append(item)

    out_manifest = output / "manifest.csv"
    fields = list(prepared[0].keys())
    with out_manifest.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(prepared)
    return out_manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--landmarks", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--size", type=int, default=256)
    args = parser.parse_args()
    try:
        result = prepare(args.root, args.manifest, args.landmarks, args.output, args.size)
    except (OSError, ValueError, GeometryError, json.JSONDecodeError) as exc:
        parser.error(str(exc))
    print(json.dumps({"manifest": str(result), "rows": sum(1 for _ in result.open(encoding="utf-8")) - 1,
                      "status": "preprocessed", "detector": "external landmarks supplied by operator"}))


if __name__ == "__main__":
    main()
