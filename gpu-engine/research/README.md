# In-house model research

This package is isolated from the production inference runtime. Install its
requirements only in a controlled research environment with a compatible
PyTorch/CUDA build.

The current ConditionalImageGenerator is a trainable network skeleton, not a
pretrained model. It has random initialization and will not perform meaningful
identity transformation until a lawful paired dataset is prepared and sufficient
GPU training and independent qualification are completed.

Do not load it in the production adapter. Do not mark any mode available.
Never train on customer uploads without a separate, explicit, revocable training
consent and a documented data governance process.

## Implemented local research pipeline

- `geometry_pipeline.py`: EXIF/RGB normalization, explicit-landmark face alignment, landmark temporal smoothing, soft-mask compositing and cosine embedding comparison. It does not detect faces or generate identity embeddings.
- `prepare_dataset.py`: local paired-image preprocessing from an operator-supplied landmark JSON file. It creates aligned triplets and SHA-256 hashes in a separate output directory. Landmarks must be measured against the normalized input image. No detector weights or remote service are downloaded or called.
- `evaluation_metrics.py`: normalized landmark error, temporal jitter and PSNR diagnostics. These are measurements, not production pass thresholds.
- `provenance.py`: signed active-consent and commercial-license verification, required by the trainer.
- Tests cover geometry validation, alignment, mask compositing, temporal smoothing, metric behavior and preprocessing manifest hashes.

Example local preprocessing:

```sh
python prepare_dataset.py --root /secure/raw-paired-data \
  --manifest /secure/raw-paired-data/manifest.csv \
  --landmarks /secure/approved-landmarks.json \
  --output /secure/prepared-paired-data --size 256
```

The landmark JSON is keyed by each original relative image path. Each entry
contains `left_eye`, `right_eye`, `nose`, `left_mouth` and `right_mouth`
as [x, y] coordinates measured after EXIF normalization and before alignment.
The landmarks must come from a locally operated, commercially cleared detector
or a qualified human annotation process. The tool deliberately does not invent
landmarks.

Paired-image training now uses a research-only objective combining pixel L1,
multi-scale L1 and Sobel-edge reconstruction losses. The trainer performs
identity-disjoint train/validation splitting, deterministic seeding, gradient
clipping, validation-driven learning-rate reduction, best-validation checkpoint
selection and SHA-256 sidecar generation. Tests exercise the objective, identity
split and training/validation epoch loop. This remains a reconstruction baseline,
not a production face transformation system: it does not yet enforce perceptual
identity similarity, landmark consistency, adversarial realism or temporal
coherence. Do not connect its research checkpoints to customer inference.


## Reproducible research checkpoints

The trainer enables deterministic PyTorch/cuDNN behavior, seeds CPU and CUDA
random generators, and seeds the shuffled training DataLoader. Each checkpoint
contains the training configuration, PyTorch version, selected device, split
counts, epoch metrics, seed and dataset-manifest SHA-256. It also writes a
sidecar JSON file containing the checkpoint SHA-256 and non-sensitive
reproducibility metadata. Checkpoints are written through a temporary file
before replacement to avoid leaving a partially written checkpoint.

These controls improve auditability but do not guarantee bit-identical results
across different GPU models, drivers, or PyTorch builds. The sidecar and
checkpoint remain research artifacts, not model approval.


## Synthetic model performance benchmark

Run the diagnostic generator benchmark on the self-operated GPU host:

```sh
python benchmark_model.py --device auto --size 256 --batch-size 1 \
  --warmup 5 --iterations 30 --output /secure/benchmark-report.json
```

Optionally supply a research checkpoint with `--checkpoint`. The benchmark
uses generated random tensors only; it does not load customer photographs or
measure identity quality. It reports latency percentiles, frame throughput,
and peak CUDA allocation when available. Random-initialization results are
diagnostic only, and even a trained research checkpoint remains unqualified
until a separate consented, held-out quality and reliability evaluation passes.


## Owned five-point facial landmark model

The repository now contains an independently trainable facial landmark
regressor:

- `face_landmark_model.py` defines a compact convolutional network that
  predicts normalized coordinates for left eye, right eye, nose, left mouth
  corner and right mouth corner.
- `landmark_dataset.py` loads local RGB images and normalized annotations,
  with path containment checks and required identity/consent/license IDs.
- `train_landmark_detector.py` trains with Smooth L1 loss, identity-disjoint
  validation, deterministic seeds, and signed active-consent/commercial-license
  verification. It writes a hashed research checkpoint and JSON sidecar.
- Tests verify tensor shape/ranges and dataset validation.

Training requires a locally curated annotation manifest with columns
`image_path, identity_id, consent_id, license_id` and the ten normalized
landmark coordinate columns defined in `landmark_dataset.py`. Coordinates
must be measured against the EXIF-corrected image and normalized to [0, 1].
The signed provenance registry must include a separate active
`model_training` consent for each identity and a current commercially approved
license for every asset. The signing key is provided through the environment
variable `SPEEDY_DATA_PROVENANCE_KEY`; never commit the key, registry containing
personal details, or source images.

Example, on a controlled self-hosted GPU workstation:

```sh
python train_landmark_detector.py --root /secure/landmark-data \
  --manifest /secure/landmark-data/landmarks.csv \
  --provenance /secure/steward-approved-registry.json \
  --output /secure/models/face-landmarks-research.pt \
  --epochs 30 --batch-size 16
```

This is an in-house model architecture, not a trained detector. It will output
meaningless coordinates until trained on a sufficiently large, diverse,
properly licensed and independently annotated dataset. It is not yet connected
to customer inference and does not qualify FACE mode. Held-out landmark error,
failure rates, pose/lighting/occlusion robustness and runtime performance must
be measured before any use in the production pipeline.


## Owned face identity encoder research

The research package now includes a second independently trainable model:

- `identity_encoder.py`: an in-house residual/depthwise convolutional
  embedding network that outputs normalized identity vectors, plus a
  supervised contrastive objective.
- `identity_dataset.py`: local identity-image loading and P-by-K
  identity-balanced batches, requiring multiple images per identity.
- `train_identity_encoder.py`: deterministic local training, signed
  active-consent and commercial-license registry verification, and hashed
  research-only checkpoints.
- Tests cover normalized embeddings, invalid inputs, contrastive-loss
  gradients, identity-balanced batches and dataset validation.

The identity manifest requires `image_path, identity_id, consent_id,
license_id`. Each identity must have multiple distinct, lawfully usable
images and active, identity-matched `model_training` consent. A data steward
must separately approve the commercial-use licence for every asset. Use only
a controlled local dataset; never put photos, identifying manifests, signed
registries or signing keys in Git.

Example:

```sh
python train_identity_encoder.py --root /secure/identity-data \
  --manifest /secure/identity-data/identities.csv \
  --provenance /secure/steward-approved-registry.json \
  --output /secure/models/identity-encoder-research.pt \
  --epochs 30 --identities-per-batch 8 --images-per-identity 4
```

This is a trainable architecture, not a trained or validated identity model.
A production-grade identity encoder still needs a large, diverse, approved
dataset; identity-disjoint held-out evaluation; false-match/false-nonmatch
analysis across pose, age, lighting and occlusion; threshold calibration;
bias and privacy review; adversarial testing; and self-hosted GPU benchmarks.
It is not wired to the inference adapter and must not be used for customer
identity matching or advertised as a qualified feature.


## Run the private CUDA training container

The repository includes a CUDA development image and a guarded launcher. Build
it on a host with Docker; the host must have a compatible NVIDIA driver and
NVIDIA Container Toolkit installed:

```sh
cd gpu-engine/research
docker build -t speedy-live-research:cuda .
```

Keep datasets, manifests, registry and signing key outside the repository.
Prepare the three private datasets using the schemas documented above. The
manifest for each dataset must be stored inside its corresponding root
directory. Then run the container, mounting each private dataset read-only
and a separate private output directory:

```sh
docker run --rm --gpus all \
  -e SPEEDY_DATA_PROVENANCE_KEY \
  -e PAIRED_ROOT=/data/paired -e PAIRED_MANIFEST=/data/paired/manifest.csv \
  -e IDENTITY_ROOT=/data/identity -e IDENTITY_MANIFEST=/data/identity/manifest.csv \
  -e LANDMARK_ROOT=/data/landmarks -e LANDMARK_MANIFEST=/data/landmarks/manifest.csv \
  -e PROVENANCE_REGISTRY=/data/registry/approved.json \
  -e OUTPUT_DIR=/models/run-001 -e EPOCHS=10 \
  -v /secure/paired:/data/paired:ro \
  -v /secure/identity:/data/identity:ro \
  -v /secure/landmarks:/data/landmarks:ro \
  -v /secure/registry:/data/registry:ro \
  -v /secure/model-output:/models \
  speedy-live-research:cuda
```

The launcher refuses to run without CUDA, all dataset paths and a signing key
of at least 32 bytes. Never put the signing key directly in shell history;
provide it through a protected environment/secret manager. Start with a short
test run and monitor GPU memory and disk use. Stop the rented instance when
the run and checkpoint verification are complete. Outputs remain research-only.
