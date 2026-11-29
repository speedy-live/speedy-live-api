# SPEEDY LIVE — Owned AI Engine Architecture

Status: research and engineering blueprint. This document does not claim a trained model exists.

## Ownership boundary
SPEEDY LIVE owns the application code, model architecture, training pipeline, inference runtime, consent checks, orchestration, and private media lifecycle. No external AI transformation API, hosted model endpoint, or third-party processing service is part of the target design.

Open-source software libraries may be used as ordinary dependencies only after license and security review. That is different from sending customer media to an outside AI provider. Model weights and training data must have documented provenance and commercial rights. The first in-house model prototype is authored in this repository; it is not yet a useful production face-swap model.

## Engine layers
1. Input and consent gateway — verifies authenticated account, explicit consent, media ownership, MIME/content, dimensions, hashes, and requested mode.
2. Media preparation — orientation normalization, color conversion, face/person region detection, landmarks, masks, pose and quality checks. Each detector/model asset requires its own license review.
3. Mode-specific model pipelines:
   - Photo: single-image conditioned transformation.
   - Face: identity-conditioned face region generation and compositing.
   - Body: person segmentation, pose/geometry conditioning and compositing.
   - Movement: motion/pose conditioning across frames.
   - Full: coordinated face/body/movement pipeline.
4. Temporal consistency — tracks identity and geometry across video frames, reduces flicker, handles occlusion and scene cuts.
5. Post-processing — color/lighting harmonization, boundary blending, output validation, metadata stripping and safety checks.
6. Inference runtime — GPU worker with bounded concurrency, cancellation, timeouts, model version pinning and private output delivery.
7. Qualification — a mode remains disabled until it passes the test gates below.

## First prototype
The research package contains an original conditional encoder-decoder network skeleton. It concatenates a source frame and an identity reference as input and predicts a candidate RGB frame. It is only an architecture experiment: it does not detect faces, align identities, segment bodies, guarantee identity preservation, or produce production-quality swaps. Randomly initialized weights must never be exposed as a customer transformation.

## Training data and objective
Training requires a legally usable, consented, identity-labelled dataset with paired source/target frames, masks or landmarks where appropriate, and a documented retention/deletion policy. Never scrape private images or use customer uploads as training material by default.

The experiment should evaluate reconstruction, perceptual similarity, identity consistency, mask/boundary quality, temporal consistency for video, and adversarial realism only where appropriate. Split data by identity to prevent leakage. Keep a fixed, consented validation set and record exact dataset manifests and hashes.

## Qualification gates (per mode)
- Asset provenance and commercial rights documented.
- Consent and ownership tests pass.
- Identity consistency and facial geometry measured on a held-out identity split.
- Occlusion, pose, lighting, skin tone, resolution and image-quality matrix tested.
- For video: temporal flicker, tracking loss, scene cuts, dropped frames and audio sync tested.
- Output integrity, privacy, metadata, deletion and access controls tested.
- GPU memory, throughput, p50/p95 latency, concurrency, cancellation and failure recovery measured.
- Independent safety review completed.

No mode is enabled because a model merely loads or returns an image. The adapter must report only explicitly qualified modes.

## Deployment rule
The API Worker is orchestration only. It is not GPU hardware. The inference service must run on compute controlled by SPEEDY LIVE, with private networking or mutually authenticated service access, encrypted storage and a dedicated secret. No Cloudflare Pages/Workers deployment is part of this plan. No GPU host is selected or provisioned by this commit.
