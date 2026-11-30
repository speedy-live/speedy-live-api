import json

import pytest

from provenance import ProvenanceError, sign_registry, verify_registry


KEY = "test-only-provenance-key-at-least-32-bytes"
ROW = {
    "identity_id": "person-1",
    "consent_id": "consent-1",
    "license_id": "license-1",
}


def registry():
    value = {
        "version": 1,
        "consents": [{
            "id": "consent-1", "identity_id": "person-1",
            "purpose": "model_training", "status": "active", "revoked_at": None,
        }],
        "licenses": [{
            "id": "license-1", "status": "approved",
            "commercial_use": True, "revoked_at": None,
        }],
    }
    value["signature"] = sign_registry(value, KEY)
    return value


def write_registry(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def test_accepts_signed_active_training_consent_and_commercial_license(tmp_path):
    path = tmp_path / "registry.json"
    write_registry(path, registry())
    verify_registry(path, [ROW], KEY)


@pytest.mark.parametrize("change", [
    {"status": "revoked"},
    {"purpose": "photo_processing"},
    {"identity_id": "another-person"},
    {"revoked_at": "2026-11-30T00:00:00Z"},
])
def test_rejects_invalid_or_revoked_consent(tmp_path, change):
    value = registry()
    value["consents"][0].update(change)
    value["signature"] = sign_registry(value, KEY)
    path = tmp_path / "registry.json"
    write_registry(path, value)
    with pytest.raises(ProvenanceError):
        verify_registry(path, [ROW], KEY)


@pytest.mark.parametrize("change", [
    {"status": "pending"},
    {"commercial_use": False},
    {"revoked_at": "2026-11-30T00:00:00Z"},
])
def test_rejects_unapproved_or_revoked_license(tmp_path, change):
    value = registry()
    value["licenses"][0].update(change)
    value["signature"] = sign_registry(value, KEY)
    path = tmp_path / "registry.json"
    write_registry(path, value)
    with pytest.raises(ProvenanceError):
        verify_registry(path, [ROW], KEY)


def test_rejects_tampered_registry_signature(tmp_path):
    value = registry()
    value["licenses"][0]["commercial_use"] = False
    path = tmp_path / "registry.json"
    write_registry(path, value)
    with pytest.raises(ProvenanceError, match="signature"):
        verify_registry(path, [ROW], KEY)


def test_rejects_missing_registry_and_missing_signing_key(tmp_path):
    with pytest.raises(ProvenanceError, match="SPEEDY_DATA_PROVENANCE_KEY"):
        verify_registry(tmp_path / "missing.json", [ROW], "")
