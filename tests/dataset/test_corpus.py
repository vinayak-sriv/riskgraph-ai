import importlib.util
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "corpus_tools", ROOT / "datasets/risk-corpus/tools/corpus.py"
)
corpus = importlib.util.module_from_spec(spec)
spec.loader.exec_module(corpus)


def test_integrity_arithmetic_splits_and_schema():
    records = corpus.validate()
    assert len(records) == 100
    assert sum(r["safe_negative"] for r in records) == 50


def test_regeneration_is_byte_deterministic():
    before = (corpus.CORPUS / "manifest.json").read_bytes()
    corpus.generate()
    assert (corpus.CORPUS / "manifest.json").read_bytes() == before


def test_pipeline_matches_provisional_oracle():
    result = corpus.evaluate(corpus.validate())
    assert result["graph_path_exact_match"] == 1
    assert result["verdict_accuracy"] == 1
    assert (result["TP"], result["FP"], result["TN"], result["FN"]) == (30, 0, 70, 0)
    decisions = result["decision_metrics"]
    assert decisions["wrong_block_on_benign"] == {"count": 0, "denominator": 50, "rate": 0.0}
    assert decisions["review_on_benign"] == {"count": 2, "denominator": 50, "rate": 0.04}
    assert decisions["positive_block_recall"]["count"] == 20
    assert decisions["positive_review_or_block_recall"]["count"] == 30
    assert decisions["uncertain_input_allow"] == {"count": 0, "denominator": 20, "rate": 0.0}
    assert {case["case_id"] for case in decisions["attention_cases"]} == {
        record["id"]
        for record in corpus.validate()
        if record["provenance"]["scenario_family"]
        in {"family-0/safe-protected-addition", "family-6/safe-protected-addition"}
    }


def test_execution_failures_are_reported_without_successful_graph_observations(monkeypatch):
    import app.main

    def fail_analysis(_request):
        raise RuntimeError("Failure detail is not copied into the evaluation report")

    monkeypatch.setattr(app.main, "analyze", fail_analysis)
    result = corpus.evaluate(corpus.validate()[:3])
    assert result["count"] == result["decision_metrics"]["failure_count"] == 3
    assert result["graph_evaluated_count"] == 0
    assert result["graph_path_exact_match"] is None
    assert result["decision_metrics"]["attention_cases"][0]["reason_codes"] == ["RuntimeError"]


def test_cli_can_evaluate_all_records_and_fails_closed_after_writing_failures(
    monkeypatch, tmp_path
):
    import app.main

    output = tmp_path / "report.json"
    monkeypatch.setattr(
        "sys.argv", ["corpus.py", "evaluate", "--split", "all", "--output", str(output)]
    )
    corpus.main()
    assert json.loads(output.read_text())["all"]["count"] == 100

    def fail_analysis(_request):
        raise RuntimeError("analysis failed")

    monkeypatch.setattr(app.main, "analyze", fail_analysis)
    with pytest.raises(SystemExit, match="Analysis execution failed"):
        corpus.main()
    assert json.loads(output.read_text())["all"]["decision_metrics"]["failure_count"] == 100


def test_metrics_are_not_constant_success():
    result = corpus.binary_metrics([True, True, False, False], [True, False, True, False])
    assert result["precision"] == result["recall"] == result["F1"] == 0.5
    row = dict(
        method="GET", endpoint="/x", authentication=True, required_role="ADMIN", sensitivity="HIGH"
    )
    result = corpus.extraction_metrics(
        [row], [{**row, "authentication": False, "sensitivity": "LOW"}]
    )
    assert result == dict(
        endpoint_extraction_accuracy=1, authorization_extraction_accuracy=0, sensitivity_accuracy=0
    )


def test_strict_labels_and_non_docker_targets_rejected():
    record = corpus.validate()[0]
    with pytest.raises(ValidationError):
        corpus.Record.model_validate({**record, "label_status": "HUMAN_VALIDATED"})
    with pytest.raises(ValidationError):
        corpus.Record.model_validate(
            {
                **record,
                "expected": {**record["expected"], "validation_target": "http://example.com"},
            }
        )


def test_duplicate_content_cannot_be_hidden_by_renaming_identity():
    import copy

    original = corpus.validate()[0]
    renamed = copy.deepcopy(original)
    renamed.update(id="rg-" + "f" * 20, split="test")
    renamed["provenance"].update(repository_family="different", scenario_family="different")
    assert corpus.content_fingerprint(original) == corpus.content_fingerprint(renamed)
