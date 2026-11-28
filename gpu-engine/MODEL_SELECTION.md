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
