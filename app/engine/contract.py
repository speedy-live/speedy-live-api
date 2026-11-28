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
    if not manifest.identity_id or not expected_owner or manifest.owner_account_id != expected_owner:
        raise ValueError("Identity does not belong to the authenticated account")
    if (not manifest.consent_granted
            or manifest.consent_purpose != "photorealistic-live-swap"
            or not manifest.consent_version):
        raise ValueError("Explicit photo-swap consent is required")
    try:
        datetime.fromisoformat(manifest.consented_at.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        raise ValueError("Consent timestamp is invalid") from None
    if not 1 <= len(manifest.photos) <= 8:
        raise ValueError("Provide between one and eight identity photos")
    for photo in manifest.photos:
        if (not photo.media_id or photo.mime_type not in {"image/jpeg", "image/png", "image/webp"}
                or not 1 <= photo.width <= 12000 or not 1 <= photo.height <= 12000
                or not _SHA256.fullmatch(photo.sha256)):
            raise ValueError("Identity photo metadata is invalid")
    if not manifest.requested_modes or any(not isinstance(mode, SwapMode) for mode in manifest.requested_modes):
        raise ValueError("At least one valid swap mode is required")
    return manifest
