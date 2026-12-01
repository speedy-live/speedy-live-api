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

The paired-image research trainer performs a deterministic identity-disjoint split and combines pixel L1, multi-scale L1 and Sobel-edge reconstruction losses. It also reports validation metrics, clips gradients, adjusts the learning rate from validation loss and saves the best validation checkpoint with a SHA-256 sidecar. This is still only a reconstruction baseline: it does not establish photorealism, identity preservation, face-swap quality or commercial readiness. A checkpoint is research-only and must not be loaded by the production adapter.


## Signed training authorization gate

The training command now requires `--provenance` and refuses to start unless
the local JSON registry is signed with a data-steward key supplied through
`SPEEDY_DATA_PROVENANCE_KEY` (at least 32 bytes) or an explicitly supplied
test/tooling key. The key must never be committed or stored beside the dataset.
The registry signature is HMAC-SHA256 over canonical JSON excluding the
`signature` field.

Registry structure:

```json
{
  "version": 1,
  "consents": [
    {
      "id": "opaque-consent-record-id",
      "identity_id": "pseudonymous-identity-id",
      "purpose": "model_training",
      "status": "active",
      "revoked_at": null
    }
  ],
  "licenses": [
    {
      "id": "opaque-license-record-id",
      "status": "approved",
      "commercial_use": true,
      "revoked_at": null
    }
  ],
  "signature": "HMAC-SHA256-hex"
}
```

Each manifest row must reference a matching active training-consent record for
the same identity and an active, commercially approved license record. A
revoked consent or license blocks training. Generate signatures only through
controlled data-steward tooling; do not invent approvals or use this technical
gate as a substitute for reviewing original legal documents. The registry
must not contain names, email addresses, raw consent documents or photographs.

Example invocation:

```sh
export SPEEDY_DATA_PROVENANCE_KEY="<secret-from-secure-key-management>"
python train.py --root /secure/dataset --manifest /secure/dataset/manifest.csv \
  --provenance /secure/dataset/provenance-registry.json --output /secure/checkpoints/research.pt
```

The existing research checkpoint remains non-production. A signed registry
does not by itself qualify a model or authorize customer inference.
