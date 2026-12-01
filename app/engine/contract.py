"""Versioned contracts for consented photorealistic identity-swap jobs.

These contracts validate requests only. They do not claim to synthesize images.
"""
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
import re

CONTRACT_VERSION = "1.0.0"
_SHA256 = re.compile(r"^[a-f0-9]{64}$", re.IGNORECASE)


class SwapMode(str, Enum):
    PHOTO = "photo"
    FACE = "face"
    BODY = "body"
    MOVEMENT = "movement"
    FULL = "full"


@dataclass(frozen=True)
class IdentityPhoto:
    media_id: str
    mime_type: str
    width: int
    height: int
    sha256: str


@dataclass(frozen=True)
class IdentityManifest:
    identity_id: str
    owner_account_id: str
    photos: tuple[IdentityPhoto, ...]
    consent_granted: bool
    consent_purpose: str
    consent_version: str
    consented_at: str
    requested_modes: tuple[SwapMode, ...]
    contract_version: str = CONTRACT_VERSION


def validate_identity_manifest(manifest: IdentityManifest, *, expected_owner: str) -> IdentityManifest:
    if manifest.contract_version != CONTRACT_VERSION:
        raise ValueError("Unsupported identity contract version")
    if (not isinstance(manifest.identity_id, str) or not manifest.identity_id.strip()
            or not isinstance(expected_owner, str) or not expected_owner
            or manifest.owner_account_id != expected_owner):
        raise ValueError("Identity does not belong to the authenticated account")
    if (manifest.consent_granted is not True
            or manifest.consent_purpose != "photorealistic-live-swap"
            or not isinstance(manifest.consent_version, str)
            or not manifest.consent_version.strip()):
        raise ValueError("Explicit photo-swap consent is required")

    # Consent timestamps must be explicit instants, not timezone-ambiguous local times.
    try:
        timestamp = manifest.consented_at
        if not isinstance(timestamp, str) or not timestamp.strip():
            raise ValueError
        parsed = datetime.fromisoformat(
            timestamp[:-1] + "+00:00" if timestamp.endswith(("Z", "z")) else timestamp
        )
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError("Consent timestamp must include a timezone") from None

    if not isinstance(manifest.photos, tuple) or not 1 <= len(manifest.photos) <= 8:
        raise ValueError("Provide between one and eight identity photos")
    for photo in manifest.photos:
        if (not isinstance(photo.media_id, str) or not photo.media_id.strip()
                or photo.mime_type not in {"image/jpeg", "image/png", "image/webp"}
                or isinstance(photo.width, bool) or not isinstance(photo.width, int)
                or isinstance(photo.height, bool) or not isinstance(photo.height, int)
                or not 1 <= photo.width <= 12000 or not 1 <= photo.height <= 12000
                or not isinstance(photo.sha256, str) or not _SHA256.fullmatch(photo.sha256)):
            raise ValueError("Identity photo metadata is invalid")
    if (not isinstance(manifest.requested_modes, tuple) or not manifest.requested_modes
            or any(not isinstance(mode, SwapMode) for mode in manifest.requested_modes)):
        raise ValueError("At least one valid swap mode is required")
    return manifest
