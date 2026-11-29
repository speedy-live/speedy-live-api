# Model selection review — 28 November 2026

## Decision

Do not install a pretrained face-animation checkpoint into the customer service yet. The source-code license is not sufficient evidence that every checkpoint, face detector, base model, training dataset and derived artifact can be used commercially. No model is approved for customer production by this review.

## Candidates reviewed

### AniPortrait
- Official project: https://github.com/Zejun-Yang/AniPortrait
- The repository describes audio-driven portrait animation and video-driven face reenactment, so it is relevant to portrait/face/movement work.
- Its repository code is Apache-2.0, but its own setup requires multiple separate pretrained assets (including Stable Diffusion v1.5, image encoder, wav2vec2 and project-specific checkpoints).
- The project's training instructions refer to VFHQ and CelebV-HQ. The data terms and the license/provenance of every required weight must be checked separately. The source-code license does not clear those assets for commercial deployment.
- It is a candidate for a controlled GPU proof-of-concept, not yet an approved commercial model. Its published setup recommends Python 3.10+ and CUDA 11.7; dependency modernization and compatibility testing are required before using current GPU hardware.

### LivePortrait
- Official project: https://github.com/KlingAIResearch/LivePortrait
- It is an efficient portrait-animation candidate with image/video-driven workflows.
- Its repository notes that the InsightFace detection models are non-commercial research-only and must be replaced for commercial use. A clean commercial path would therefore require a separately licensed detector and a complete audit of all checkpoint/model terms.
- Do not download or deploy the default InsightFace weights for SPEEDY LIVE commercial use.

### PortraitDirector (CVPR 2026)
- The CVPR 2026 paper reports streaming 512x512 face reenactment at 20 FPS and approximately 800 ms end-to-end latency on an RTX 5090.
- This is a research-paper performance result on specified hardware, not a SPEEDY LIVE benchmark or proof of our required commercial license. Review released code, checkpoints and terms before considering integration.

## Product fit and limitations

These portrait animation candidates do not by themselves implement all five SPEEDY LIVE modes. A talking-head/face reenactment model is not automatically a full-body identity replacement, body swap, or arbitrary movement transfer system. Each mode needs its own model path, input/output contract, safety checks and quality/performance qualification.

## Required clearance before model installation

1. Record official source URL, exact commit/release, license text and attribution obligations.
2. Record every checkpoint's source, hash, model-card license and restrictions.
3. Audit each base model, detector, segmentation model, audio model and preprocessing dependency.
4. Audit training-data terms and any restrictions on commercial use or derived weights.
5. Confirm target GPU architecture, VRAM, CUDA/PyTorch compatibility and supported precision.
6. Benchmark with consented evaluation material; record identity consistency, lip-sync, pose range, temporal flicker, artifacts, throughput, p50/p95 latency, memory and concurrent sessions.
7. Enable a mode only after written asset clearance and passing its quality, privacy and performance gates.

## Research sources

- AniPortrait official repository and setup: https://github.com/Zejun-Yang/AniPortrait
- LivePortrait official repository and licensing notes: https://github.com/KlingAIResearch/LivePortrait
- PortraitDirector CVPR 2026 paper: https://openaccess.thecvf.com/content/CVPR2026/papers/Ji_PortraitDirector_A_Hierarchical_Disentanglement_Framework_for_Controllable_and_Real-time_Facial_CVPR_2026_paper.pdf


## Follow-up review — 29 November 2026

### Viggle-Animate (new candidate; not approved)

- Official model card: https://huggingface.co/Viggle/Viggle-Animate
- The model card describes video character replacement and says its weights are a derivative of MiniMax H3; the MiniMax H3 Community License therefore applies. Apache-2.0 covers only the listed inference/example code, not the derived weights.
- The card describes a 33B-parameter BF16 model. This is a substantial GPU-memory and hosting commitment; it is not a sensible first deployment without a measured hardware budget and a controlled benchmark.
- The card explicitly says the model cannot verify identity or consent. SPEEDY LIVE would have to enforce consent and authorization upstream.
- Decision: keep as a research candidate only. Obtain legal review of the complete community license and service-provider obligations, inspect every dependency and weight, and benchmark hardware cost before considering any hosted commercial use.

### LivePortrait commercial path

- The official repository's code license does not by itself establish commercial clearance for every model asset. The project documents non-commercial restrictions for its default InsightFace detection weights.
- A replacement detector must be independently licensed for commercial inference, and its exact version, weights, provenance and redistribution/hosting terms must be recorded.
- Decision: do not use a third-party mirror's license label as proof that upstream weights have been relicensed. Obtain written provenance and verify upstream terms for every file.

### Current model gate

No model weights have been added to this repository. No GPU endpoint is published. No customer media should be sent to the inference service. The adapter remains fail-closed until a model and all required assets pass legal, safety, quality and hardware qualification.
