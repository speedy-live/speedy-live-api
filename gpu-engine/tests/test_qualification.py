import pytest
from app.qualification import QualificationError, validate_qualification_report

MODEL_HASH = "a" * 64
DATA_HASH = "b" * 64
POLICY = {
    "photo": {"identity_similarity": {"min": 0.9}, "latency_ms_p95": {"max": 500}},
    "face": {"identity_similarity": {"min": 0.95}},
}


def valid_report():
    return {
        "schema_version": "1.0",
        "model": {"sha256": MODEL_HASH},
        "evaluation": {
            "dataset_sha256": DATA_HASH, "split": "held_out",
            "identity_disjoint": True, "consent_verified": True,
            "license_verified": True, "independent_review": True,
            "sample_count": 1200, "evaluator_id": "independent-review-team",
        },
        "modes": {
            "photo": {"identity_similarity": 0.94, "latency_ms_p95": 420},
            "face": {"identity_similarity": 0.92},
            "body": {"visual_quality": 0.99},
        },
    }


def test_only_modes_meeting_separate_approved_policy_are_returned():
    assert validate_qualification_report(valid_report(), expected_model_sha256=MODEL_HASH,
                                         approved_policy=POLICY) == ("photo",)


@pytest.mark.parametrize("field,value", [
    ("split", "training"), ("identity_disjoint", False),
    ("consent_verified", False), ("license_verified", False),
    ("independent_review", False), ("sample_count", 0), ("evaluator_id", ""),
])
def test_unacceptable_evaluation_evidence_fails_closed(field, value):
    report = valid_report()
    report["evaluation"][field] = value
    with pytest.raises(QualificationError):
        validate_qualification_report(report, expected_model_sha256=MODEL_HASH,
                                      approved_policy=POLICY)


def test_model_hash_mismatch_fails_closed():
    with pytest.raises(QualificationError, match="does not match"):
        validate_qualification_report(valid_report(), expected_model_sha256="c" * 64,
                                      approved_policy=POLICY)


def test_non_finite_or_missing_metric_cannot_qualify_mode():
    report = valid_report()
    report["modes"]["photo"]["identity_similarity"] = float("nan")
    assert validate_qualification_report(report, expected_model_sha256=MODEL_HASH,
                                         approved_policy=POLICY) == ()


def test_unknown_or_unapproved_modes_are_never_returned():
    report = valid_report()
    report["modes"]["unknown"] = {"quality": 1.0}
    assert validate_qualification_report(report, expected_model_sha256=MODEL_HASH,
                                         approved_policy=POLICY) == ("photo",)


def test_policy_requires_exactly_one_bound_per_metric():
    policy = {"photo": {"identity_similarity": {"min": 0.9, "max": 1.0}}}
    assert validate_qualification_report(valid_report(), expected_model_sha256=MODEL_HASH,
                                         approved_policy=policy) == ()


def test_bad_digest_is_rejected():
    report = valid_report()
    report["evaluation"]["dataset_sha256"] = "not-a-hash"
    with pytest.raises(QualificationError):
        validate_qualification_report(report, expected_model_sha256=MODEL_HASH,
                                      approved_policy=POLICY)
