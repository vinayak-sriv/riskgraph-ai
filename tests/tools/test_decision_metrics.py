"""Exercise incorrect decisions, excluded cases, and explicit rate denominators."""

import pytest

from tools.evaluation.decision_metrics import DecisionObservation, decision_metrics


def test_decision_errors_and_uncertain_inputs_are_not_graph_metrics():
    cases = [
        DecisionObservation("safe-allow", "BENIGN", "ALLOW"),
        DecisionObservation("safe-review", "BENIGN", "REVIEW"),
        DecisionObservation("safe-block", "BENIGN", "BLOCK"),
        DecisionObservation("positive-block", "POSITIVE", "BLOCK"),
        DecisionObservation("positive-review", "POSITIVE", "REVIEW"),
        DecisionObservation("positive-missed", "POSITIVE", "ALLOW"),
        DecisionObservation("ambiguous-review", "AMBIGUOUS", "REVIEW"),
        DecisionObservation("malformed-allowed", "MALFORMED", "ALLOW"),
    ]
    result = decision_metrics(cases)
    assert result["wrong_block_on_benign"] == {"count": 1, "denominator": 3, "rate": 1 / 3}
    assert result["review_on_benign"]["count"] == 1
    assert result["missed_positive_allow"]["rate"] == 1 / 3
    assert result["positive_block_recall"]["rate"] == 1 / 3
    assert result["positive_review_or_block_recall"]["rate"] == 2 / 3
    assert result["uncertain_input_allow"] == {"count": 1, "denominator": 2, "rate": 0.5}
    assert {k: result["block_metrics"][k] for k in ("TP", "FP", "TN", "FN")} == {
        "TP": 1,
        "FP": 1,
        "TN": 2,
        "FN": 2,
    }
    assert {k: result["review_or_block_metrics"][k] for k in ("TP", "FP", "TN", "FN")} == {
        "TP": 2,
        "FP": 2,
        "TN": 1,
        "FN": 1,
    }
    assert {case["issue"] for case in result["attention_cases"]} == {
        "WRONG_BLOCK",
        "REVIEW_ON_BENIGN",
        "MISSED_POSITIVE",
        "UNCERTAIN_INPUT_ALLOWED",
    }


def test_failure_unsupported_and_unlabeled_cases_cannot_inflate_accuracy():
    result = decision_metrics(
        [
            DecisionObservation("safe", "BENIGN", "ALLOW"),
            DecisionObservation("failed", "BENIGN", "REVIEW", "FAILED", ("ANALYSIS_TIMEOUT",)),
            DecisionObservation("unsupported", "POSITIVE", None, "UNSUPPORTED"),
            DecisionObservation("unlabeled", "UNLABELED", "BLOCK"),
        ]
    )
    assert result["total_count"] == 4
    assert result["completed_count"] == 2
    assert result["failure_count"] == result["unsupported_count"] == result["unlabeled_count"] == 1
    assert result["labeled_decision_coverage"] == {"count": 1, "denominator": 3, "rate": 1 / 3}
    assert result["review_on_benign"] == {"count": 0, "denominator": 1, "rate": 0.0}
    assert result["positive_block_recall"]["rate"] is None
    assert result["block_metrics"]["FN"] == result["block_metrics"]["FP"] == 0
    assert result["attention_cases"][0]["reason_codes"] == ["ANALYSIS_TIMEOUT"]


def test_empty_evaluation_has_no_claimed_zero_error_rate():
    result = decision_metrics([])
    assert result["total_count"] == 0
    assert result["wrong_block_on_benign"]["rate"] is None
    assert result["labeled_decision_coverage"]["rate"] is None
    assert result["block_metrics"]["precision"] is None


def test_duplicate_cases_and_invalid_completed_observations_are_rejected():
    case = DecisionObservation("same", "BENIGN", "ALLOW")
    with pytest.raises(ValueError, match="Duplicate"):
        decision_metrics([case, case])
    with pytest.raises(ValueError, match="requires a verdict"):
        DecisionObservation("missing", "POSITIVE", None)
