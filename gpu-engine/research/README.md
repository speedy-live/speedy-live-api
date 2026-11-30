# In-house model research

This package is isolated from the production inference runtime. Install its
requirements only in a controlled research environment with a compatible
PyTorch/CUDA build.

The current ConditionalImageGenerator is a trainable network skeleton, not a
pretrained model. It has random initialization and will not perform meaningful
identity transformation until a lawful paired dataset, preprocessing pipeline,
training objective, validation protocol and sufficient GPU training are built.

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

Training still uses the research-only L1 baseline and conditional U-Net
scaffold. It is not a production face transformation system. The next major
work is a properly licensed local face detector/identity encoder, richer
identity/perceptual/landmark losses, a lawful paired dataset, model training,
held-out evaluation, and GPU performance qualification. Do not connect the
research checkpoint to customer inference.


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
