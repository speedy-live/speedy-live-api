"""Fail-closed validation of independently approved model qualification reports.

This module validates evidence; it does not train, benchmark, or certify a model.
Thresholds must come from an independently approved policy, never from the report.
"""
from __future__ import annotations
import math
import re
from collections.abc import Mapping

MODES = frozenset({"photo", "face", "body", "movement", "full"})
_SHA256 = re.compile(r"^[a-f0-9]{64}$", re.IGNORECASE)


class QualificationError(ValueError):
    """Raised when model evidence is incomplete, mismatched, or below policy."""


def _digest(value: object, field: str) -> str:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise QualificationError(f"{field} must be a SHA-256 hex digest")
    return value.lower()


def validate_qualification_report(report: Mapping, *, expected_model_sha256: str,
                                  approved_policy: Mapping) -> tuple[str, ...]:
    """Return modes passing all evidence checks and independently set metric limits."""
    if not isinstance(report, Mapping) or not isinstance(approved_policy, Mapping):
        raise QualificationError("Report and approved policy must be mappings")
    expected_hash = _digest(expected_model_sha256, "expected_model_sha256")
    if report.get("schema_version") != "1.0":
        raise QualificationError("Unsupported qualification report schema")
    model = report.get("model")
    if not isinstance(model, Mapping) or _digest(model.get("sha256"), "model.sha256") != expected_hash:
        raise QualificationError("Qualification report does not match the expected model weights")
    evaluation = report.get("evaluation")
    if not isinstance(evaluation, Mapping):
        raise QualificationError("Evaluation evidence is required")
    _digest(evaluation.get("dataset_sha256"), "evaluation.dataset_sha256")
    if evaluation.get("split") != "held_out" or evaluation.get("identity_disjoint") is not True:
        raise QualificationError("Evaluation must use an identity-disjoint held-out set")
    if evaluation.get("consent_verified") is not True or evaluation.get("license_verified") is not True:
        raise QualificationError("Dataset consent and commercial-use licensing must be verified")
    if evaluation.get("independent_review") is not True:
        raise QualificationError("Independent evaluation review is required")
    count = evaluation.get("sample_count")
    if isinstance(count, bool) or not isinstance(count, int) or count < 1:
        raise QualificationError("Evaluation sample_count must be a positive integer")
    evaluator = evaluation.get("evaluator_id")
    if not isinstance(evaluator, str) or not evaluator.strip():
        raise QualificationError("A named independent evaluator is required")
    results = report.get("modes")
    if not isinstance(results, Mapping) or not results:
        raise QualificationError("Per-mode evaluation results are required")
    qualified = []
    for mode, metrics in results.items():
        if mode not in MODES or mode not in approved_policy:
            continue
        limits = approved_policy[mode]
        if not isinstance(metrics, Mapping) or not isinstance(limits, Mapping) or not limits:
            continue
        passed = True
        for metric, rule in limits.items():
            value = metrics.get(metric)
            if (isinstance(value, bool) or not isinstance(value, (int, float))
                    or not math.isfinite(float(value)) or not isinstance(rule, Mapping)):
                passed = False
                break
            has_min, has_max = "min" in rule, "max" in rule
            if has_min == has_max:
                passed = False
                break
            bound = rule["min"] if has_min else rule["max"]
            if isinstance(bound, bool) or not isinstance(bound, (int, float)) or not math.isfinite(float(bound)):
                passed = False
                break
            if (has_min and float(value) < float(bound)) or (has_max and float(value) > float(bound)):
                passed = False
                break
        if passed:
            qualified.append(mode)
    return tuple(mode for mode in ("photo", "face", "body", "movement", "full") if mode in qualified)
