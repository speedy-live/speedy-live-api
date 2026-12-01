from app.engine.contract import (
    IdentityManifest, IdentityPhoto, SwapMode, validate_identity_manifest,
)
from app.engine.runtime import EngineNotReadyError, UnavailableSwapEngine
import pytest


def manifest(**changes):
    values = dict(
        identity_id="identity-1", owner_account_id="customer-1",
        photos=(IdentityPhoto("media-1", "image/jpeg", 800, 1000, "a" * 64),),
        consent_granted=True, consent_purpose="photorealistic-live-swap",
        consent_version="v1", consented_at="2026-11-28T12:00:00+00:00",
        requested_modes=(SwapMode.FACE,)
    )
    values.update(changes)
    return IdentityManifest(**values)


def test_valid_identity_manifest_is_accepted():
    value = manifest()
    assert validate_identity_manifest(value, expected_owner="customer-1") is value


def test_identity_cannot_be_used_by_another_account():
    with pytest.raises(ValueError, match="does not belong"):
        validate_identity_manifest(manifest(), expected_owner="someone-else")


def test_consent_is_mandatory():
    with pytest.raises(ValueError, match="consent"):
        validate_identity_manifest(manifest(consent_granted=False), expected_owner="customer-1")


def test_photo_hash_must_be_sha256():
    photo = IdentityPhoto("media-1", "image/jpeg", 800, 1000, "bad")
    with pytest.raises(ValueError, match="metadata"):
        validate_identity_manifest(manifest(photos=(photo,)), expected_owner="customer-1")


@pytest.mark.asyncio
async def test_unavailable_engine_never_fabricates_a_frame():
    engine = UnavailableSwapEngine()
    capability = await engine.capability()
    assert capability.available is False
    assert capability.qualified is False
    with pytest.raises(EngineNotReadyError):
        await engine.process_frame("session-1", b"camera-frame", {})


def test_consent_timestamp_must_include_timezone():
    with pytest.raises(ValueError, match="timezone"):
        validate_identity_manifest(
            manifest(consented_at="2026-11-28T12:00:00"),
            expected_owner="customer-1",
        )


def test_consent_timestamp_accepts_utc_z_suffix():
    value = manifest(consented_at="2026-11-28T12:00:00Z")
    assert validate_identity_manifest(value, expected_owner="customer-1") is value


@pytest.mark.parametrize("timestamp", [None, "", "not-a-timestamp"])
def test_consent_timestamp_rejects_invalid_values(timestamp):
    with pytest.raises(ValueError, match="timezone"):
        validate_identity_manifest(
            manifest(consented_at=timestamp),
            expected_owner="customer-1",
        )


def test_consent_timestamp_must_include_timezone():
    with pytest.raises(ValueError, match="timezone"):
        validate_identity_manifest(manifest(consented_at="2026-11-28T12:00:00"), expected_owner="customer-1")


def test_consent_timestamp_accepts_utc_z_suffix():
    value = manifest(consented_at="2026-11-28T12:00:00Z")
    assert validate_identity_manifest(value, expected_owner="customer-1") is value


@pytest.mark.parametrize("timestamp", [None, "", "not-a-timestamp"])
def test_consent_timestamp_rejects_invalid_values(timestamp):
    with pytest.raises(ValueError, match="timezone"):
        validate_identity_manifest(manifest(consented_at=timestamp), expected_owner="customer-1")
