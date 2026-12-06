"""The source evaluator must measure observed evidence and retain failed cases."""

import copy
import hashlib
import json

import pytest

from tools.evaluation import source_corpus as source


def row(**changes):
    return {
        "endpoint": "/customers",
        "method": "GET",
        "controller": "CustomerController",
        "authentication": True,
        "required_role": "ADMIN",
        "service": "CustomerService",
        "repository": "CustomerRepository",
        "resource": "Customer",
        "sensitivity": "HIGH",
        **changes,
    }


def record(tmp_path):
    before, after = b"class Before {}\n", b"class After {}\n"
    (tmp_path / "before.java").write_bytes(before)
    (tmp_path / "after.java").write_bytes(after)
    return {
        "id": "rg-" + "a" * 20,
        "scenario": "safe-cosmetic",
        "provenance": {
            "before_source": "before.java",
            "after_source": "after.java",
            "before_sha256": hashlib.sha256(before).hexdigest(),
            "after_sha256": hashlib.sha256(after).hexdigest(),
        },
        "expected": {"before_ir": [row()], "after_ir": [row()], "preliminary_verdict": "ALLOW"},
    }


def test_fixture_reuse_verifies_commits_and_refuses_unregistered_directories(tmp_path):
    case = record(tmp_path)
    root = tmp_path / "repositories"
    request = source.prepare_record(case, tmp_path, root)
    assert request["old_commit"] != request["new_commit"]
    assert source.prepare_record(case, tmp_path, root) == request
    manifest = root / case["id"] / "fixture.json"
    manifest.unlink()
    with pytest.raises(ValueError, match="unregistered"):
        source.prepare_record(case, tmp_path, root)


def test_multi_resource_extraction_counts_extras_and_does_not_overwrite_a_route():
    expected = [
        row(),
        row(repository="PaymentRepository", resource="Payment", sensitivity="CRITICAL"),
    ]
    actual = [row(authentication=False, required_role=None)]
    counts = source.extraction_counts(expected, actual)
    assert counts["matched_routes"] == counts["route_union"] == 1
    assert counts["matched_authorization"] == 0
    assert counts["matched_sensitivity"] == 1
    assert counts["resource_union"] == 2
    assert counts["canonical_ir_exact_match"] is False
    counts = source.extraction_counts([row(), row(sensitivity="MEDIUM")], [row()])
    assert counts["matched_sensitivity"] == 0
    assert counts["resource_union"] == 1


def test_source_mode_uses_actual_quality_and_reports_missing_endpoints(monkeypatch, tmp_path):
    case = record(tmp_path)
    registered = {"repository_path": str(tmp_path), "old_commit": "a" * 40, "new_commit": "b" * 40}
    monkeypatch.setattr(source, "prepare_record", lambda *_args: registered)
    observed = {
        "provenance": registered,
        "pre_validation_verdict": "REVIEW",
        "reason_codes": ["INCOMPLETE"],
        "quality": {"confidence": "LOW", "coverage_ratio": 0.0, "incomplete": True},
        "source_evidence": {"before": [], "after": []},
        "diagnostics": [{"code": "UNRESOLVED_CALL"}],
        "risk_result": {"risk_before": 0, "risk_after": 0, "risk_delta": 0},
        "scan_id": "scan",
        "analyzer_version": "test",
        "analyzer_config_hash": "config",
    }

    class Session:
        def call(self, route, request):
            assert route == "/analyses"
            assert request == registered
            return copy.deepcopy(observed)

    result = source.evaluate_source(
        [case],
        corpus_root=tmp_path,
        fixture_root=tmp_path,
        session=Session(),
        label_for=lambda _r: "BENIGN",
    )
    assert result["extraction_metrics"]["endpoint_extraction_accuracy"] == 0
    assert result["extraction_metrics"]["authorization_extraction_accuracy"] == 0
    assert result["extraction_coverage"] == 0
    assert result["decision_metrics"]["review_on_benign"]["count"] == 1
    assert result["cases"][0]["policy_verdict_match"] is False
    assert result["diagnostic_case_counts"] == {"UNRESOLVED_CALL": 1}

    del observed["analyzer_version"]
    result = source.evaluate_source(
        [case],
        corpus_root=tmp_path,
        fixture_root=tmp_path,
        session=Session(),
        label_for=lambda _r: "BENIGN",
    )
    assert result["decision_metrics"]["failure_count"] == 1
    assert result["extraction_metrics"]["endpoint_extraction_accuracy"] is None
    assert result["decision_metrics"]["completed_count"] == 0


def test_unsupported_source_and_untrusted_provenance_are_explicit(monkeypatch, tmp_path):
    case = record(tmp_path)
    monkeypatch.setattr(source, "prepare_record", lambda *_args: {})
    result = source.evaluate_source(
        [case],
        corpus_root=tmp_path,
        fixture_root=tmp_path,
        session=object(),
        label_for=lambda _r: "BENIGN",
    )
    assert result["decision_metrics"]["failure_count"] == 1
    assert result["extraction_coverage"] is None

    registered = {"repository_path": str(tmp_path), "old_commit": "a" * 40, "new_commit": "b" * 40}
    monkeypatch.setattr(source, "prepare_record", lambda *_args: registered)

    class UnsupportedSession:
        def call(self, *_args):
            raise RuntimeError("UNSUPPORTED_FRAMEWORK")

    result = source.evaluate_source(
        [case],
        corpus_root=tmp_path,
        fixture_root=tmp_path,
        session=UnsupportedSession(),
        label_for=lambda _r: "POSITIVE",
    )
    assert result["decision_metrics"]["unsupported_count"] == 1
    assert result["decision_metrics"]["positive_block_recall"]["rate"] is None


def test_registered_fixture_cannot_redirect_the_analyzed_repository(tmp_path):
    case = record(tmp_path)
    root = tmp_path / "repositories"
    request = source.prepare_record(case, tmp_path, root)
    request["repository_path"] = str(tmp_path / "other")
    (root / case["id"] / "fixture.json").write_text(json.dumps(request))
    with pytest.raises(ValueError, match="differs"):
        source.prepare_record(case, tmp_path, root)
