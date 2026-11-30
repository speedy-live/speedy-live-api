"""Signed, local-only training provenance registry.

This verifies a data steward's signed approval records. It does not replace
legal review or prove the underlying consent; the signing key must be held
outside the dataset and repository.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path


class ProvenanceError(ValueError):
    pass


def _canonical(value: dict) -> bytes:
    unsigned = {key: item for key, item in value.items() if key != "signature"}
    return json.dumps(unsigned, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sign_registry(registry: dict, key: str) -> str:
    """Helper for controlled data-steward tooling; never store key in the registry."""
    if not isinstance(key, str) or len(key.encode("utf-8")) < 32:
        raise ProvenanceError("The provenance signing key must contain at least 32 bytes.")
    return hmac.new(key.encode("utf-8"), _canonical(registry), hashlib.sha256).hexdigest()


def verify_registry(path: str | Path, rows: list[dict], key: str | None = None) -> None:
    """Require signed active training consent and commercially approved licenses."""
    secret = key if key is not None else os.environ.get("SPEEDY_DATA_PROVENANCE_KEY", "")
    if not isinstance(secret, str) or len(secret.encode("utf-8")) < 32:
        raise ProvenanceError("SPEEDY_DATA_PROVENANCE_KEY is missing or too short.")
    registry_path = Path(path).resolve()
    if not registry_path.is_file():
        raise ProvenanceError("Signed provenance registry does not exist.")
    try:
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ProvenanceError("Signed provenance registry is not valid JSON.") from exc
    if not isinstance(registry, dict) or registry.get("version") != 1:
        raise ProvenanceError("Unsupported provenance registry version.")
    supplied = registry.get("signature")
    expected = sign_registry(registry, secret)
    if not isinstance(supplied, str) or not hmac.compare_digest(supplied, expected):
        raise ProvenanceError("Provenance registry signature is invalid.")

    consents = registry.get("consents")
    licenses = registry.get("licenses")
    if not isinstance(consents, list) or not isinstance(licenses, list):
        raise ProvenanceError("Registry must contain consent and license records.")
    consent_by_id = {item.get("id"): item for item in consents if isinstance(item, dict) and item.get("id")}
    license_by_id = {item.get("id"): item for item in licenses if isinstance(item, dict) and item.get("id")}
    if len(consent_by_id) != len(consents) or len(license_by_id) != len(licenses):
        raise ProvenanceError("Registry record IDs must be present and unique.")

    for row in rows:
        consent = consent_by_id.get(row.get("consent_id"))
        if (not consent or consent.get("status") != "active"
                or consent.get("purpose") != "model_training"
                or consent.get("identity_id") != row.get("identity_id")
                or consent.get("revoked_at") not in (None, "")):
            raise ProvenanceError("A dataset row lacks active, identity-matched model-training consent.")
        license_record = license_by_id.get(row.get("license_id"))
        if (not license_record or license_record.get("status") != "approved"
                or license_record.get("commercial_use") is not True
                or license_record.get("revoked_at") not in (None, "")):
            raise ProvenanceError("A dataset row lacks an active commercially approved asset license.")
