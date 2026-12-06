"""Guard blind review, source identity, and real-pilot metric denominators."""

import copy
import json

import pytest
from jsonschema import ValidationError

from tools.evaluation import pr_pilot as pilot


@pytest.fixture(autouse=True)
def configured_test_root(monkeypatch, tmp_path):
    monkeypatch.setenv("RISKGRAPH_ALLOWED_REPOSITORY_ROOTS", str(tmp_path))


def records():
    return [
        {"id": "pp-a", "split": "development"},
        {"id": "pp-b", "split": "development"},
        {"id": "pp-final", "split": "final"},
    ]


def requests(tmp_path):
    return {
        rid: {"repository_path": str(tmp_path), "old_commit": "a" * 40, "new_commit": "b" * 40}
        for rid in ("pp-a", "pp-b")
    }


class Session:
    def __init__(self, response=None, error=None):
        self.calls = []
        self.response = response
        self.error = error

    def call(self, route, payload):
        self.calls.append((route, payload))
        if self.error:
            raise self.error
        return {
            "status": "COMPLETE",
            "provenance": payload,
            "pre_validation_verdict": "BLOCK",
            "reason_codes": [],
            "scan_id": "scan",
            "analyzer_version": "test",
            "analyzer_config_hash": "config",
            "quality": {"coverage_ratio": 0.5, "confidence": "LOW"},
            "coverage": {},
            "diagnostics": [],
            "source_evidence": {"before": [], "after": []},
            "risk_result": {},
            **(self.response or {}),
        }


@pytest.mark.parametrize("missing", ["MISSING_REVIEW", "UNRESOLVED_DISAGREEMENT"])
def test_no_analysis_before_both_blind_reviews_and_adjudication(tmp_path, missing):
    session = Session()
    with pytest.raises(ValueError, match="before scanning"):
        pilot.evaluate_development(
            records(), requests(tmp_path), {"pp-a": "NEGATIVE", "pp-b": missing}, session
        )
    assert not session.calls


def test_final_requests_are_refused_before_any_call(tmp_path):
    session = Session()
    pending = requests(tmp_path)
    pending["pp-final"] = pending["pp-a"]
    with pytest.raises(ValueError, match="exactly the development"):
        pilot.evaluate_development(records(), pending, {}, session)
    assert not session.calls


def test_excluded_mechanisms_do_not_become_benign_false_positives(tmp_path):
    session = Session()
    result = pilot.evaluate_development(
        records(),
        requests(tmp_path),
        {"pp-a": "NEGATIVE", "pp-b": "AUTHENTICATED_WEAKENING"},
        session,
    )
    assert len(session.calls) == 2 and {r for r, _ in session.calls} == {"/analyses"}
    assert result["selected_count"] == result["attempted_count"] == 2
    assert result["decision_metrics"]["total_count"] == 1
    assert result["decision_metrics"]["wrong_block_on_benign"] == {
        "count": 1,
        "denominator": 1,
        "rate": 1,
    }
    assert result["outcomes_by_reference_label"]["AUTHENTICATED_WEAKENING"] == {"BLOCK": 1}
    assert result["decision_metrics"]["positive_block_recall"]["rate"] is None
    assert result["decision_metrics"]["block_metrics"]["F1"] is None
    assert result["cases"][0]["quality"]["coverage_ratio"] == 0.5


def test_exposed_reviews_are_visible_but_never_scanned(tmp_path):
    session = Session()
    result = pilot.evaluate_development(
        records(), requests(tmp_path), {"pp-a": "EXPOSED", "pp-b": "POSITIVE"}, session
    )
    assert len(session.calls) == result["attempted_count"] == 1
    assert result["excluded_exposure_count"] == 1
    assert result["decision_metrics"]["positive_block_recall"]["rate"] == 1


@pytest.mark.parametrize(
    "response",
    [
        {
            "provenance": {
                "repository_path": "/other",
                "old_commit": "c" * 40,
                "new_commit": "b" * 40,
            }
        },
        {"status": "FAILED"},
        {"pre_validation_verdict": "invented"},
    ],
)
def test_bad_results_abort_before_the_next_case(tmp_path, response):
    session = Session(response)
    with pytest.raises(pilot.EvaluationIntegrityError):
        pilot.evaluate_development(
            records(), requests(tmp_path), {"pp-a": "NEGATIVE", "pp-b": "OUT_OF_SCOPE"}, session
        )
    assert len(session.calls) == 1


def test_unsupported_cases_and_failures_are_not_zero_error_successes(tmp_path):
    result = pilot.evaluate_development(
        records(),
        requests(tmp_path),
        {"pp-a": "POSITIVE", "pp-b": "OUT_OF_SCOPE"},
        Session(error=pilot.PlatformRequestError("/analyses", 422, "UNSUPPORTED_FRAMEWORK")),
    )
    assert result["outcome_counts"] == {"UNSUPPORTED": 2}
    assert result["decision_metrics"]["unsupported_count"] == 1
    assert result["decision_metrics"]["positive_block_recall"]["rate"] is None


def test_error_text_does_not_determine_unsupported_status(tmp_path):
    with pytest.raises(RuntimeError, match="UNSUPPORTED_FRAMEWORK"):
        pilot.evaluate_development(
            records(),
            requests(tmp_path),
            {"pp-a": "NEGATIVE", "pp-b": "OUT_OF_SCOPE"},
            Session(error=RuntimeError("UNSUPPORTED_FRAMEWORK")),
        )


def test_transport_failure_is_visible_as_a_failed_attempt(tmp_path):
    result = pilot.evaluate_development(
        records(),
        requests(tmp_path),
        {"pp-a": "NEGATIVE", "pp-b": "OUT_OF_SCOPE"},
        Session(error=TimeoutError()),
    )
    assert result["outcome_counts"] == {"FAILED": 2}
    assert result["decision_metrics"]["failure_count"] == 1


@pytest.mark.parametrize(
    "code,error_type",
    [
        ("PROVENANCE_MISMATCH", pilot.EvaluationIntegrityError),
        ("INVALID_DEPENDENCY_RESPONSE", pilot.EvaluationIntegrityError),
        ("REPOSITORY_NOT_ALLOWED", pilot.EvaluationPreflightError),
    ],
)
def test_structured_integrity_and_configuration_errors_abort(tmp_path, code, error_type):
    session = Session(error=pilot.PlatformRequestError("/analyses", 502, code))
    with pytest.raises(error_type):
        pilot.evaluate_development(
            records(), requests(tmp_path), {"pp-a": "NEGATIVE", "pp-b": "POSITIVE"}, session
        )
    assert len(session.calls) == 1


def test_roots_preflight_rejects_one_bad_request_before_any_call(tmp_path):
    allowed = tmp_path / "allowed"
    denied = tmp_path / "allowed-sibling"
    allowed.mkdir()
    denied.mkdir()
    pending = requests(allowed)
    pending["pp-b"]["repository_path"] = str(denied)
    session = Session()
    with pytest.raises(pilot.EvaluationPreflightError, match="outside the allowed roots"):
        pilot.evaluate_development(
            records(),
            pending,
            {"pp-a": "NEGATIVE", "pp-b": "POSITIVE"},
            session,
            allowed_roots=[allowed],
        )
    assert not session.calls


def test_degraded_is_a_completed_decision_with_separate_status_counts(tmp_path):
    result = pilot.evaluate_development(
        records(),
        requests(tmp_path),
        {"pp-a": "NEGATIVE", "pp-b": "OUT_OF_SCOPE"},
        Session({"status": "DEGRADED", "pre_validation_verdict": "REVIEW"}),
    )
    assert result["degraded_count"] == 2
    assert result["scan_status_counts"] == {"DEGRADED": 2}
    assert result["decision_metrics"]["review_on_benign"]["rate"] == 1


def label_files(tmp_path):
    schema = tmp_path / "schema.json"
    schema.write_text(
        json.dumps(
            {
                "type": "object",
                "required": ["record_id", "labeller", "label", "saw_tool_output"],
                "properties": {"saw_tool_output": {"const": False}},
            }
        ),
        newline="\n",
    )
    rows = [
        {"record_id": "pp-a", "labeller": who, "label": value, "saw_tool_output": False}
        for who, value in [("Sanidhya", "NEGATIVE"), ("Vinayak", "POSITIVE")]
    ]
    path = tmp_path / "labels.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), newline="\n")
    return schema, path, rows


def test_references_preserve_disagreement_and_require_matching_adjudication(tmp_path):
    schema, path, _ = label_files(tmp_path)
    reviewers = ["Sanidhya", "Vinayak"]
    result = pilot.references(records(), path, schema, reviewers)
    assert result["pp-a"] == "UNRESOLVED_DISAGREEMENT" and result["pp-b"] == "MISSING_REVIEW"
    resolved = tmp_path / "resolved.csv"
    resolved.write_text(
        "record_id,Sanidhya,Vinayak,resolution,resolved_by\npp-a,NEGATIVE,POSITIVE,OUT_OF_SCOPE,Mentor\n",
        newline="\n",
    )
    assert pilot.references(records(), path, schema, reviewers, resolved)["pp-a"] == "OUT_OF_SCOPE"
    resolved.write_text(
        resolved.read_text().replace("pp-a,NEGATIVE", "pp-a,POSITIVE"), newline="\n"
    )
    with pytest.raises(ValueError, match="original votes"):
        pilot.references(records(), path, schema, reviewers, resolved)


def test_adjudication_cannot_replace_two_agreeing_votes(tmp_path):
    schema, path, rows = label_files(tmp_path)
    rows[1]["label"] = "NEGATIVE"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), newline="\n")
    resolved = tmp_path / "resolved.csv"
    resolved.write_text(
        "record_id,Sanidhya,Vinayak,resolution,resolved_by\npp-a,NEGATIVE,NEGATIVE,POSITIVE,Mentor\n",
        newline="\n",
    )
    with pytest.raises(ValueError, match="agreeing reviewers"):
        pilot.references(records(), path, schema, ["Sanidhya", "Vinayak"], resolved)


def test_materials_snapshot_records_actual_head_and_exposure(tmp_path):
    import subprocess

    def git(*args):
        return subprocess.check_output(["git", "-C", str(tmp_path), *args]).decode().strip()

    for name in pilot.MATERIAL_FILES:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("guide or exposure contents\n", newline="\n")
    git("init", "-q")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.com")
    git("add", ".")
    git("commit", "-qm", "materials")
    snapshot = pilot.materials_snapshot(tmp_path)
    assert snapshot["materials_head"] == git("rev-parse", "HEAD")
    assert snapshot["materials_head"] != pilot.REVIEWED_MATERIALS_COMMIT
    assert snapshot["selection_freeze_commit"] == pilot.REVIEWED_MATERIALS_COMMIT
    assert snapshot["labeller_exposure"]["contents"] == "guide or exposure contents\n"
    exposure = tmp_path / "datasets/pr-pilot/sheets/LABELLER_EXPOSURE.md"
    assert snapshot["labeller_exposure"]["sha256"] == pilot.digest(exposure)


def test_exposure_and_duplicate_or_unknown_votes_are_not_eligible(tmp_path):
    schema, path, rows = label_files(tmp_path)
    reviewers = ["Sanidhya", "Vinayak"]
    quarantine = tmp_path / "labels.jsonl.quarantined.jsonl"
    quarantine.write_text(
        json.dumps({"record_id": "pp-a", "labeller": "Vinayak"}) + "\n", newline="\n"
    )
    assert pilot.references(records(), path, schema, reviewers)["pp-a"] == "EXPOSED"
    for bad in [rows[0], {**rows[0], "record_id": "pp-unknown"}]:
        path.write_text("".join(json.dumps(r) + "\n" for r in [*rows, bad]), newline="\n")
        with pytest.raises(ValueError, match="Unknown or duplicate"):
            pilot.references(records(), path, schema, reviewers)
    bad = copy.deepcopy(rows)
    bad[0]["saw_tool_output"] = True
    path.write_text("".join(json.dumps(r) + "\n" for r in bad), newline="\n")
    with pytest.raises(ValidationError):
        pilot.references(records(), path, schema, reviewers)


def test_modified_frozen_manifest_is_refused_before_source_access(tmp_path):
    folder = tmp_path / "datasets/pr-pilot/samples"
    folder.mkdir(parents=True)
    (folder / "records.jsonl").write_text("{}\n", newline="\n")
    with pytest.raises(ValueError, match="Frozen records"):
        pilot.load_pilot(tmp_path, tmp_path / "clones")
