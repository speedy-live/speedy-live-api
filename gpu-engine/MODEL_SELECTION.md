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

## Follow-up review — 15 December 2026

### PersonaLive (portrait animation proof-of-concept candidate; not production-approved)

- Model card: https://huggingface.co/ballemann/PersonaLive
- Upstream implementation: https://github.com/GVCLab/PersonaLive
- The model card labels the released weights Apache-2.0 and describes streamable portrait animation at approximately 12 GB VRAM. It documents image-reference plus live driving input and a streaming inference path.
- This is the strongest current low-cost starting candidate for a real human portrait-animation proof of concept: natural face/head expression animation, rather than a landmark overlay or skeleton.
- The model card's Apache label is not sufficient on its own. Before any commercial use, audit the upstream repository license, each downloaded checkpoint, Stable Diffusion image-variation/VAE base assets, training-data terms, detector/face assets, and redistribution/service terms. Record hashes and provenance for every asset.
- It is a portrait model, not a full-body identity-preserving replacement model. Do not advertise body, full, arbitrary movement or video-call swap as supported from this model alone.
- Hardware: upstream describes approximately 12 GB VRAM for portrait animation. A 24 GB RTX 4090 is a sensible isolated first benchmark target, not a promise of real-time throughput or concurrent capacity.
- Decision: eligible for a private, consented, non-customer proof-of-concept after the full asset audit. It is not yet cleared for production or customer media.

### Full-body research candidates

- X-Dyna (official code: https://github.com/bytedance/X-Dyna) demonstrates expressive full-human image animation with temporal consistency and face control. Its repository states a minimum 20 GB GPU memory for 16-frame generation and recommends 80 GB. The release's research-only data/weights restrictions mean it is not approved for SPEEDY LIVE commercial service.
- LHM (https://github.com/aigc3d/LHM) reconstructs animatable 3D human representations from one image. It is not selected for the product because the desired output is a photorealistic human video, not a 3D avatar/mesh experience.
- A separate commercially cleared full-body video-generation model is still required. Do not combine an unlicensed research checkpoint with the portrait model and call the result production-ready.

### First GPU proof-of-concept budget

- Use an isolated, on-demand GPU pod rather than a permanent server.
- Initial benchmark target: NVIDIA RTX 4090 with 24 GB VRAM, private/secure host class, Linux, CUDA-compatible PyTorch, FFmpeg and encrypted private model/media storage.
- Runpod's published Secure Cloud RTX 4090 price was $0.89/GPU-hour when reviewed on 15 December 2026. GPU price excludes storage, network transfer, taxes and any other provider charges; verify live checkout pricing before starting.
- At that published rate, 2 hours is approximately $1.78 and 10 hours approximately $8.90 before those additional charges. Shut the pod down when not actively testing.
- Do not use a community/interruptible host for private customer photographs. Use only synthetic test material or explicitly consented test photos for the first proof of concept.

### Execution gates

1. Obtain explicit approval for a capped GPU spend and provider account access.
2. Provision one private 24 GB GPU pod; do not deploy it as a public endpoint.
3. Audit and pin every PersonaLive source commit and model/base-weight license; reject the model if any required asset is not cleared.
4. Install dependencies and weights on the GPU host; run a consented still-photo + driving-video proof of concept and save output privately.
5. Measure identity preservation, natural blinking/mouth/head motion, flicker, frame rate, latency, VRAM and failure cases.
6. Only after a successful benchmark, implement the authenticated GPU service adapter and connect the website/API.
7. Treat full-body, video swap and live-call transformation as separate qualification tracks. Do not enable modes based on the portrait benchmark.

No GPU host is provisioned by this review. No model weights or customer media have been downloaded to a GPU provider.



## Corrective license review — 15 December 2026

A direct review of the official upstream repository changes the PersonaLive decision above:

- The upstream README states: "This project is released for academic research only." The repository's Apache-2.0 code license does not override that separate stated restriction or automatically grant commercial rights to all pretrained weights and dependencies.
- The model card's Apache-2.0 metadata is not sufficient to resolve the conflict between the repository's research-only disclaimer and the licensing/provenance of every checkpoint and base asset.
- The official repository also announces EditaLive as an updated version with full-body animation and editing abilities, but the same repository's research-only disclaimer means it is not cleared for commercial SPEEDY LIVE service on the evidence currently available.
- Decision: **do not integrate PersonaLive or EditaLive into the commercial customer inference path** unless the rights holder provides written permission that clearly covers commercial hosted-service use and all required assets are independently cleared. A private technical experiment is not authorization to offer it to customers.
- The earlier "eligible for a private proof-of-concept after audit" note is superseded by this corrective decision. No model weights have been downloaded or run.

Sources:
- Official upstream repository and its academic-research-only disclaimer: https://github.com/GVCLab/PersonaLive
- Official repository license file: https://github.com/GVCLab/PersonaLive/blob/main/LICENSE
- Official model card: https://huggingface.co/ballemann/PersonaLive


### AniPortrait (next portrait POC candidate; not yet approved)

- Official repository: https://github.com/Zejun-Yang/AniPortrait
- The repository code is Apache-2.0. Its README documents both video-driven face reenactment and audio-driven portrait animation, so it is a better functional match for the first face-animation milestone than a still-image-only swap API.
- The README requires the project's own checkpoints (denoising_unet, reference_unet, pose_guider, motion_module, audio models and frame interpolation weights) plus separate base assets: Stable Diffusion 1.5, sd-vae-ft-mse, an image encoder, wav2vec2 and additional motion-module weights. Every one of these assets needs its own exact version, hash, license and commercial hosted-service review. Apache-2.0 on the repository code does not license those separate weights or training datasets.
- The repository's setup pins an older stack (including PyTorch 2.0.1, CUDA 11.7-era dependencies and diffusers 0.24.0). Expect a compatibility and security review before adapting it to the isolated SPEEDY LIVE service.
- Training instructions reference VFHQ and CelebV-HQ. Dataset terms, consent/provenance and rights to train and serve derived weights must be checked; do not download or train on those datasets until cleared.
- Product fit: candidate for portrait face reenactment and audio-driven talking-head animation. It does not by itself satisfy full-body identity replacement, body swap or live-call transformation.
- Decision: **shortlist for a paper-and-asset license audit, not approved for download, GPU execution or customer use yet.** First obtain a complete asset manifest and clear commercial rights for every required checkpoint/base asset/dataset. Then build a pinned isolated environment and benchmark on synthetic or explicitly consented test material.

Sources:
- Official repository README and Apache-2.0 code license: https://github.com/Zejun-Yang/AniPortrait
- Official upstream README lists all required trained and base model assets and video/audio inference paths: https://github.com/Zejun-Yang/AniPortrait#download-weights
- Upstream Apache-2.0 license: https://github.com/Zejun-Yang/AniPortrait/blob/main/LICENSE