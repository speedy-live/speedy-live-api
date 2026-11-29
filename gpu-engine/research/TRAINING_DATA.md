# Research training data contract

The trainer accepts a CSV manifest stored inside the dataset root. Required columns:

- source_path: relative path to the frame/image to transform.
- identity_path: relative path to the authorized identity reference.
- target_path: relative path to the desired paired output.
- identity_id: stable pseudonymous identity group key used for identity-disjoint splits.
- consent_id: auditable record of explicit training consent.
- license_id: auditable record identifying the legal basis and asset license.

The loader rejects missing files, path traversal, empty provenance fields and incomplete manifests. This technical validation cannot establish that a consent or license is genuine; an authorized data steward must verify those records before training.

Keep data encrypted and access-controlled. Do not put source images, personal names, email addresses, or raw consent documents in Git. Do not use customer media as training material by default. Training consent must be separate from permission to perform a customer-requested transformation, revocable where legally required, and reflected in deletion workflows.

The initial trainer performs a deterministic identity-disjoint split, supervised L1 optimization and validation loss reporting. This is only a baseline experiment. It does not establish photorealism, identity preservation, face swap quality or commercial readiness. A checkpoint is research-only and must not be loaded by the production adapter.
