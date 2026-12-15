"""Runtime wrapper that refuses inference without hash-matched qualification evidence.

This wrapper does not create a model or independently certify evaluation results.
The wrapped adapter must itself load real weights and implement actual inference.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Protocol

from .adapter import AdapterStatus, MODES, UnavailableAdapter
from .qualification import QualificationError, validate_qualification_report


class CandidateAdapter(Protocol):
    async def status(self) -> AdapterStatus: ...
    async def infer(self, *, mode: str, source: bytes, identity: bytes) -> bytes: ...
    async def animate_portrait(self, *, identity_image: bytes, driving_video: bytes) -> bytes: ...


class QualifiedAdapter:
    """Gate a real candidate adapter using mounted, independently approved evidence."""

    def __init__(self, candidate: CandidateAdapter, *, checkpoint_path: str,
                 report_path: str, policy_path: str):
        self._candidate = candidate
        self._checkpoint = Path(checkpoint_path)
        self._report = Path(report_path)
        self._policy = Path(policy_path)

    def _qualified_modes(self) -> tuple[str, ...]:
        for path in (self._checkpoint, self._report, self._policy):
            if not path.is_file() or path.is_symlink():
                raise QualificationError("Qualification assets must be regular mounted files")
        checkpoint_hash = hashlib.sha256(self._checkpoint.read_bytes()).hexdigest()
        report = json.loads(self._report.read_text(encoding="utf-8"))
        policy = json.loads(self._policy.read_text(encoding="utf-8"))
        return validate_qualification_report(
            report, expected_model_sha256=checkpoint_hash, approved_policy=policy
        )

    async def status(self) -> AdapterStatus:
        try:
            evidence_modes = self._qualified_modes()
            candidate = await self._candidate.status()
            if not candidate.loaded or not candidate.model_name or not candidate.model_version:
                raise QualificationError("The candidate model is not loaded with a named version")
            candidate_modes = set(candidate.qualified_modes)
            allowed = tuple(mode for mode in MODES if mode in evidence_modes and mode in candidate_modes)
            if not allowed:
                raise QualificationError("No candidate mode is both loaded and independently qualified")
            return AdapterStatus(
                loaded=True, qualified_modes=allowed, model_name=candidate.model_name,
                model_version=candidate.model_version,
                reason="Model checkpoint hash and independent qualification evidence verified.",
            )
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError, QualificationError) as exc:
            return AdapterStatus(
                loaded=False, qualified_modes=(), model_name=None, model_version=None,
                reason=f"Qualification gate closed: {str(exc)[:240]}",
            )
        except Exception:
            return AdapterStatus(
                loaded=False, qualified_modes=(), model_name=None, model_version=None,
                reason="Qualification gate closed: candidate status could not be verified.",
            )

    async def infer(self, *, mode: str, source: bytes, identity: bytes) -> bytes:
        status = await self.status()
        if not status.loaded or mode not in status.qualified_modes:
            raise RuntimeError("Inference is disabled because this model mode is not qualified.")
        return await self._candidate.infer(mode=mode, source=source, identity=identity)

    async def animate_portrait(self, *, identity_image: bytes, driving_video: bytes) -> bytes:
        status = await self.status()
        if not status.loaded or "face" not in status.qualified_modes:
            raise RuntimeError("Portrait animation is disabled because FACE mode is not qualified.")
        return await self._candidate.animate_portrait(
            identity_image=identity_image,
            driving_video=driving_video,
        )


def build_qualified_adapter(candidate: CandidateAdapter | None, *,
                            checkpoint_path: str | None,
                            report_path: str | None,
                            policy_path: str | None) -> CandidateAdapter:
    """Return fail-closed default unless a real adapter and all evidence paths exist."""
    if not candidate or not checkpoint_path or not report_path or not policy_path:
        return UnavailableAdapter()
    return QualifiedAdapter(
        candidate, checkpoint_path=checkpoint_path,
        report_path=report_path, policy_path=policy_path,
    )
