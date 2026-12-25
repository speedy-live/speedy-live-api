#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

: "${PAIRED_ROOT:?Set PAIRED_ROOT to the private paired-image dataset directory}"
: "${PAIRED_MANIFEST:?Set PAIRED_MANIFEST to the paired-image CSV manifest}"
: "${IDENTITY_ROOT:?Set IDENTITY_ROOT to the private identity dataset directory}"
: "${IDENTITY_MANIFEST:?Set IDENTITY_MANIFEST to the identity CSV manifest}"
: "${LANDMARK_ROOT:?Set LANDMARK_ROOT to the private landmark dataset directory}"
: "${LANDMARK_MANIFEST:?Set LANDMARK_MANIFEST to the landmark CSV manifest}"
: "${PROVENANCE_REGISTRY:?Set PROVENANCE_REGISTRY to the steward-signed registry}"
: "${SPEEDY_DATA_PROVENANCE_KEY:?Set SPEEDY_DATA_PROVENANCE_KEY in the private environment}"
: "${OUTPUT_DIR:=/models/research-run}"
: "${EPOCHS:=10}"

if (( ${#SPEEDY_DATA_PROVENANCE_KEY} < 32 )); then
  echo "Refusing training: provenance signing key must contain at least 32 bytes." >&2
  exit 2
fi
if ! [[ "$EPOCHS" =~ ^[1-9][0-9]*$ ]]; then
  echo "EPOCHS must be a positive integer." >&2
  exit 2
fi
for path in "$PAIRED_ROOT" "$PAIRED_MANIFEST" "$IDENTITY_ROOT" "$IDENTITY_MANIFEST" "$LANDMARK_ROOT" "$LANDMARK_MANIFEST" "$PROVENANCE_REGISTRY"; do
  if [[ ! -e "$path" ]]; then
    echo "Required private training path does not exist: $path" >&2
    exit 2
  fi
done

python - <<'PY'
import torch
assert torch.cuda.is_available(), "CUDA GPU required; CPU training is disabled."
assert torch.version.cuda is not None, "Installed PyTorch is not a CUDA build."
print("PyTorch:", torch.__version__)
print("CUDA:", torch.version.cuda)
for index in range(torch.cuda.device_count()):
    print(f"GPU {index}: {torch.cuda.get_device_name(index)}")
PY
command -v nvidia-smi >/dev/null 2>&1 || { echo "nvidia-smi is unavailable; check NVIDIA container runtime." >&2; exit 2; }
nvidia-smi

# Validate signed consent, commercial licenses, manifests, image decoding,
# identity-batch feasibility and prepared-image hashes before spending GPU time.
python validate_training_data.py \
  --paired-root "$PAIRED_ROOT" --paired-manifest "$PAIRED_MANIFEST" \
  --identity-root "$IDENTITY_ROOT" --identity-manifest "$IDENTITY_MANIFEST" \
  --landmark-root "$LANDMARK_ROOT" --landmark-manifest "$LANDMARK_MANIFEST" \
  --provenance "$PROVENANCE_REGISTRY"

mkdir -p "$OUTPUT_DIR"
chmod 700 "$OUTPUT_DIR"

python train.py --root "$PAIRED_ROOT" --manifest "$PAIRED_MANIFEST" \
  --provenance "$PROVENANCE_REGISTRY" \
  --output "$OUTPUT_DIR/paired-image-research.pt" --epochs "$EPOCHS"

python train_identity_encoder.py --root "$IDENTITY_ROOT" --manifest "$IDENTITY_MANIFEST" \
  --provenance "$PROVENANCE_REGISTRY" \
  --output "$OUTPUT_DIR/identity-encoder-research.pt" --epochs "$EPOCHS"

python train_landmark_detector.py --root "$LANDMARK_ROOT" --manifest "$LANDMARK_MANIFEST" \
  --provenance "$PROVENANCE_REGISTRY" \
  --output "$OUTPUT_DIR/landmark-detector-research.pt" --epochs "$EPOCHS"

python - "$OUTPUT_DIR" <<'PY'
import hashlib, json, sys
from pathlib import Path
root = Path(sys.argv[1]).resolve()
records = []
for path in sorted(root.glob("*.pt")):
    records.append({
        "file": path.name,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "bytes": path.stat().st_size,
        "status": "research_only_not_qualified_for_customer_inference",
    })
summary = {
    "artifacts": records,
    "warning": "Research checkpoints are not approved for customer inference.",
}
(root / "training-summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
print(json.dumps(summary))
PY
