"""Decision metrics from independently assigned labels and observed outcomes.

These metrics do not infer labels from graph paths, risk scores, or policy verdicts.
Failed and unsupported analyses remain visible outside successful-decision rates.
"""

from collections import Counter
from dataclasses import dataclass
from typing import Literal

Label = Literal["BENIGN", "POSITIVE", "AMBIGUOUS", "MALFORMED", "UNLABELED"]
Verdict = Literal["ALLOW", "REVIEW", "BLOCK"]
Status = Literal["COMPLETED", "FAILED", "UNSUPPORTED"]
LABELS = ("BENIGN", "POSITIVE", "AMBIGUOUS", "MALFORMED", "UNLABELED")
OUTCOMES = ("ALLOW", "REVIEW", "BLOCK", "FAILED", "UNSUPPORTED")


@dataclass(frozen=True)
class DecisionObservation:
    case_id: str
    label: Label
    verdict: Verdict | None
    status: Status = "COMPLETED"
    reason_codes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.case_id or self.label not in LABELS:
            raise ValueError("A case identity and explicit evaluation label are required")
        if self.status not in ("COMPLETED", "FAILED", "UNSUPPORTED"):
            raise ValueError("Unknown analysis status")
        if self.verdict is not None and self.verdict not in ("ALLOW", "REVIEW", "BLOCK"):
            raise ValueError("Unknown decision verdict")
        if self.status == "COMPLETED" and self.verdict is None:
            raise ValueError("Completed analysis requires a verdict")

    @property
    def outcome(self) -> str:
        return self.verdict if self.status == "COMPLETED" else self.status


def _rate(count: int, denominator: int) -> dict:
    return {
        "count": count,
        "denominator": denominator,
        "rate": count / denominator if denominator else None,
    }


def _binary_metrics(cases: list[DecisionObservation], positive_verdicts: set[str]) -> dict:
    pairs = [(case.label == "POSITIVE", case.verdict in positive_verdicts) for case in cases]
    tp = sum(expected and predicted for expected, predicted in pairs)
    fp = sum(not expected and predicted for expected, predicted in pairs)
    tn = sum(not expected and not predicted for expected, predicted in pairs)
    fn = sum(expected and not predicted for expected, predicted in pairs)
    return {
        "TP": tp,
        "FP": fp,
        "TN": tn,
        "FN": fn,
        "precision": _rate(tp, tp + fp)["rate"],
        "recall": _rate(tp, tp + fn)["rate"],
        "F1": _rate(2 * tp, 2 * tp + fp + fn)["rate"],
        "false_positive_rate": _rate(fp, fp + tn)["rate"],
        "false_negative_rate": _rate(fn, fn + tp)["rate"],
    }


def decision_metrics(observations: list[DecisionObservation]) -> dict:
    """Report decision burden separately from graph correctness and policy agreement.

    Rates with no applicable observations are null, rather than a claimed zero.
    Only completed BENIGN/POSITIVE cases enter the binary confusion matrices.
    """
    if len({case.case_id for case in observations}) != len(observations):
        raise ValueError("Duplicate case identities would inflate evaluation counts")
    matrix = {label: dict.fromkeys(OUTCOMES, 0) for label in LABELS}
    for case in observations:
        matrix[case.label][case.outcome] += 1
    labeled = [case for case in observations if case.label in ("BENIGN", "POSITIVE")]
    completed = [case for case in labeled if case.status == "COMPLETED"]
    benign = matrix["BENIGN"]
    positive = matrix["POSITIVE"]
    benign_count = sum(benign[outcome] for outcome in ("ALLOW", "REVIEW", "BLOCK"))
    positive_count = sum(positive[outcome] for outcome in ("ALLOW", "REVIEW", "BLOCK"))
    uncertain = [
        case
        for case in observations
        if case.label in ("AMBIGUOUS", "MALFORMED") and case.status == "COMPLETED"
    ]
    attention_cases = []
    for case in observations:
        if case.status != "COMPLETED":
            issue = case.status
        elif case.label == "BENIGN" and case.verdict in ("REVIEW", "BLOCK"):
            issue = "WRONG_BLOCK" if case.verdict == "BLOCK" else "REVIEW_ON_BENIGN"
        elif case.label == "POSITIVE" and case.verdict == "ALLOW":
            issue = "MISSED_POSITIVE"
        elif case.label in ("AMBIGUOUS", "MALFORMED") and case.verdict == "ALLOW":
            issue = "UNCERTAIN_INPUT_ALLOWED"
        else:
            continue
        attention_cases.append(
            {
                "case_id": case.case_id,
                "label": case.label,
                "verdict": case.verdict,
                "status": case.status,
                "issue": issue,
                "reason_codes": list(case.reason_codes),
            }
        )
    statuses = Counter(case.status for case in observations)
    return {
        "schema_version": "1.0.0",
        "label_source": "Explicit scenario or reviewer labels; never predicted verdicts",
        "rate_scope": "Completed BENIGN/POSITIVE cases; exclusions and denominators are explicit",
        "total_count": len(observations),
        "completed_count": statuses["COMPLETED"],
        "failure_count": statuses["FAILED"],
        "unsupported_count": statuses["UNSUPPORTED"],
        "unlabeled_count": sum(case.label == "UNLABELED" for case in observations),
        "labeled_decision_coverage": _rate(len(completed), len(labeled)),
        "outcomes_by_label": matrix,
        "wrong_block_on_benign": _rate(benign["BLOCK"], benign_count),
        "review_on_benign": _rate(benign["REVIEW"], benign_count),
        "review_or_block_on_benign": _rate(benign["REVIEW"] + benign["BLOCK"], benign_count),
        "missed_positive_allow": _rate(positive["ALLOW"], positive_count),
        "positive_block_recall": _rate(positive["BLOCK"], positive_count),
        "positive_review_or_block_recall": _rate(
            positive["REVIEW"] + positive["BLOCK"], positive_count
        ),
        "uncertain_input_allow": _rate(
            sum(case.verdict == "ALLOW" for case in uncertain), len(uncertain)
        ),
        "block_metrics": _binary_metrics(completed, {"BLOCK"}),
        "review_or_block_metrics": _binary_metrics(completed, {"REVIEW", "BLOCK"}),
        "attention_cases": sorted(attention_cases, key=lambda case: case["case_id"]),
    }
