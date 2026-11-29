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

Next engineering tasks:
1. Add dataset manifest validation and identity-disjoint train/validation splits.
2. Implement preprocessing and mask/landmark targets using cleared assets.
3. Implement supervised training, checkpoint hashing and reproducibility.
4. Add evaluation for identity, geometry, artifacts and temporal stability.
5. Benchmark on the selected self-controlled GPU hardware.
6. Only then design a production adapter for a specifically qualified mode.
