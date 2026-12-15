import hashlib
import json

import pytest

from app.adapter import AdapterStatus
from app.qualified_adapter import QualifiedAdapter, build_qualified_adapter


class Candidate:
    def __init__(self):
        self.called = False
        self.animation_called = False

    async def status(self):
        return AdapterStatus(True, ("photo", "face"), "owned-model", "v1", "loaded")

    async def infer(self, *, mode, source, identity):
        self.called = True
        return b"real-inference-output"

    async def animate_portrait(self, *, identity_image, driving_video):
        self.animation_called = True
        return b"real-video-output"


def files(tmp_path, *, report_hash=None, policy=None):
    checkpoint = tmp_path / "weights.bin"
    checkpoint.write_bytes(b"checkpoint bytes")
    digest = hashlib.sha256(checkpoint.read_bytes()).hexdigest()
    report = {
        "schema_version": "1.0",
        "model": {"sha256": report_hash or digest},
        "evaluation": {
            "dataset_sha256": "a" * 64,
            "split": "held_out",
            "identity_disjoint": True,
            "consent_verified": True,
            "license_verified": True,
            "independent_review": True,
            "sample_count": 100,
            "evaluator_id": "independent-reviewer",
        },
        "modes": {"photo": {"identity_score": 0.99}, "face": {"identity_score": 0.97}},
    }
    report_path = tmp_path / "qualification.json"
    report_path.write_text(json.dumps(report))
    policy_path = tmp_path / "policy.json"
    policy_path.write_text(json.dumps(policy or {
        "photo": {"identity_score": {"min": 0.95}},
        "face": {"identity_score": {"min": 0.95}},
    }))
    return str(checkpoint), str(report_path), str(policy_path)


@pytest.mark.asyncio
async def test_qualified_adapter_requires_hash_matched_report_and_policy(tmp_path):
    paths = files(tmp_path)
    candidate = Candidate()
    adapter = QualifiedAdapter(candidate, checkpoint_path=paths[0], report_path=paths[1], policy_path=paths[2])
    status = await adapter.status()
    assert status.loaded
    assert status.qualified_modes == ("photo", "face")
    assert await adapter.infer(mode="photo", source=b"source", identity=b"identity") == b"real-inference-output"
    assert candidate.called


@pytest.mark.asyncio
async def test_hash_mismatch_closes_gate_and_never_calls_candidate(tmp_path):
    paths = files(tmp_path, report_hash="b" * 64)
    candidate = Candidate()
    adapter = QualifiedAdapter(candidate, checkpoint_path=paths[0], report_path=paths[1], policy_path=paths[2])
    status = await adapter.status()
    assert not status.loaded
    assert status.qualified_modes == ()
    with pytest.raises(RuntimeError):
        await adapter.infer(mode="photo", source=b"x", identity=b"y")
    assert not candidate.called


@pytest.mark.asyncio
async def test_unapproved_mode_is_not_exposed_even_if_candidate_supports_it(tmp_path):
    paths = files(tmp_path, policy={"photo": {"identity_score": {"min": 0.98}}})
    adapter = QualifiedAdapter(Candidate(), checkpoint_path=paths[0], report_path=paths[1], policy_path=paths[2])
    status = await adapter.status()
    assert status.qualified_modes == ("photo",)


@pytest.mark.asyncio
async def test_missing_assets_fail_closed(tmp_path):
    adapter = QualifiedAdapter(Candidate(), checkpoint_path=str(tmp_path / "missing"), report_path="x", policy_path="y")
    status = await adapter.status()
    assert not status.loaded
    assert status.qualified_modes == ()


def test_factory_never_enables_candidate_without_all_evidence_paths():
    adapter = build_qualified_adapter(Candidate(), checkpoint_path="weights", report_path=None, policy_path="policy")
    assert adapter.__class__.__name__ == "UnavailableAdapter"



@pytest.mark.asyncio
async def test_portrait_animation_requires_face_qualification_and_forwards_video(tmp_path):
    paths = files(tmp_path)
    candidate = Candidate()
    adapter = QualifiedAdapter(candidate, checkpoint_path=paths[0], report_path=paths[1], policy_path=paths[2])
    output = await adapter.animate_portrait(identity_image=b"identity-photo", driving_video=b"driving-mp4")
    assert output == b"real-video-output"
    assert candidate.animation_called


@pytest.mark.asyncio
async def test_portrait_animation_fails_closed_without_face_qualification(tmp_path):
    paths = files(tmp_path, policy={"photo": {"identity_score": {"min": 0.95}}})
    candidate = Candidate()
    adapter = QualifiedAdapter(candidate, checkpoint_path=paths[0], report_path=paths[1], policy_path=paths[2])
    with pytest.raises(RuntimeError, match="FACE mode is not qualified"):
        await adapter.animate_portrait(identity_image=b"identity-photo", driving_video=b"driving-mp4")
    assert not candidate.animation_called
