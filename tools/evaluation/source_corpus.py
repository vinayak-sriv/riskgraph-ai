"""Measure the authored parser corpus through the local platform's real pipeline.

Fixtures are immutable two-commit repositories. Target sources and build scripts
are never executed, and no HTTP authorization tests are performed by this tool.
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

from tools.evaluation.decision_metrics import DecisionObservation, decision_metrics

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/dev"))
from create_mvp_samples import commit_fixture, git  # noqa: E402
from platform_session import PlatformSession  # noqa: E402

SOURCE_PATH = "src/main/java/Fixture.java"


def prepare_record(record: dict, corpus_root: Path, fixture_root: Path) -> dict:
    """Reuse only verified fixtures; never overwrite an unregistered directory."""
    sources = [
        (corpus_root / record["provenance"][revision + "_source"]).read_bytes()
        for revision in ("before", "after")
    ]
    hashes = [hashlib.sha256(source).hexdigest() for source in sources]
    if hashes != [record["provenance"][revision + "_sha256"] for revision in ("before", "after")]:
        raise ValueError("Corpus source integrity mismatch")
    name = record["id"]
    if not re.fullmatch(r"rg-[0-9a-f]{20}", name):
        raise ValueError("Unsafe corpus identity")
    fixture_root.mkdir(parents=True, exist_ok=True)
    repo = fixture_root / name
    if repo.is_symlink() or not repo.resolve().is_relative_to(fixture_root.resolve()):
        raise ValueError("Fixture resolves outside the registered root")
    manifest = repo / "fixture.json"
    if repo.exists():
        if not manifest.is_file():
            raise ValueError("Refusing to overwrite an unregistered fixture directory")
        request = json.loads(manifest.read_text(encoding="utf-8"))
        if (
            request["source_hashes"] != hashes
            or request["case_id"] != name
            or Path(request["repository_path"]) != repo.resolve()
        ):
            raise ValueError("Registered fixture differs from corpus source")
        for revision, source in zip(("old", "new"), sources, strict=True):
            commit = request[revision + "_commit"]
            if not re.fullmatch(r"[0-9a-f]{40}", commit):
                raise ValueError("Immutable fixture commit required")
            actual = subprocess.check_output(
                [
                    "git",
                    "-c",
                    "core.hooksPath=/dev/null",
                    "-C",
                    str(repo),
                    "show",
                    commit + ":" + SOURCE_PATH,
                ],
                timeout=10,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            if actual != source:
                raise ValueError("Registered commit source integrity mismatch")
        return request
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "core.autocrlf", "false")
    before = commit_fixture(repo, {SOURCE_PATH: sources[0].decode("utf-8")})
    after = commit_fixture(repo, {SOURCE_PATH: sources[1].decode("utf-8")}, parent=before)
    request = {
        "case_id": name,
        "repository_path": str(repo.resolve()),
        "old_commit": before,
        "new_commit": after,
        "source_hashes": hashes,
    }
    manifest.write_text(json.dumps(request, indent=2) + "\n", encoding="utf-8", newline="\n")
    return request


def canonical_rows(evidence: list[dict]) -> list[dict]:
    """Count every emitted dependency path, including multiple resources per route."""
    rows = []
    for item in evidence:
        endpoint = item["endpoint"]
        paths = item["dependency_paths"]
        if not paths:
            rows.append(dict(endpoint))
        for path in paths:
            rows.append(
                {
                    **endpoint,
                    **{
                        key: path[key]
                        for key in ("service", "repository", "resource", "sensitivity")
                    },
                }
            )
    return rows


def extraction_counts(expected: list[dict], actual: list[dict]) -> dict:
    def grouped(rows, fields):
        values = {}
        for row in rows:
            key = (row["method"], row["endpoint"])
            values.setdefault(key, set()).add(tuple(row[field] for field in fields))
        return values

    expected_auth = grouped(expected, ("authentication", "required_role"))
    actual_auth = grouped(actual, ("authentication", "required_role"))
    routes = expected_auth.keys() | actual_auth.keys()
    common = expected_auth.keys() & actual_auth.keys()

    def sensitivity(rows):
        values = {}
        for row in rows:
            key = (row["method"], row["endpoint"], row["resource"])
            values.setdefault(key, set()).add(row["sensitivity"])
        return values

    expected_sensitivity, actual_sensitivity = sensitivity(expected), sensitivity(actual)
    resource_keys = expected_sensitivity.keys() | actual_sensitivity.keys()
    common_resources = expected_sensitivity.keys() & actual_sensitivity.keys()
    return {
        "expected_routes": len(expected_auth),
        "actual_routes": len(actual_auth),
        "route_union": len(routes),
        "matched_routes": len(common),
        "matched_authorization": sum(expected_auth[key] == actual_auth[key] for key in common),
        "resource_union": len(resource_keys),
        "matched_sensitivity": sum(
            expected_sensitivity[key] == actual_sensitivity[key] for key in common_resources
        ),
        "canonical_ir_exact_match": sorted(json.dumps(row, sort_keys=True) for row in expected)
        == sorted(json.dumps(row, sort_keys=True) for row in actual),
    }


def evaluate_source(records, *, corpus_root, fixture_root, label_for, session=None, compose=False):
    session = session if session is not None else PlatformSession()
    observations, cases = [], []
    totals = Counter()
    confidences = Counter()
    diagnostics = Counter()
    coverage = []
    for record in records:
        started = time.perf_counter()
        case = {"case_id": record["id"], "scenario": record["scenario"]}
        try:
            registered = prepare_record(record, corpus_root, fixture_root)
            request = {
                key: registered[key] for key in ("repository_path", "old_commit", "new_commit")
            }
            if compose:
                relative = Path(request["repository_path"]).relative_to(ROOT / "samples/generated")
                request["repository_path"] = "/analysis-repositories/" + relative.as_posix()
            case["request"] = request
            scan = session.call("/analyses", request)
            provenance = scan["provenance"]
            if any(provenance[key] != request[key] for key in ("old_commit", "new_commit")):
                raise ValueError("Returned source commits do not match the fixture")
            if Path(provenance["repository_path"]) != Path(request["repository_path"]):
                raise ValueError("Returned repository does not match the fixture")
            if scan.get("status") == "FAILED":
                raise RuntimeError("Platform analysis failed")
            verdict = scan["pre_validation_verdict"]
            revisions = {}
            case_counts = Counter()
            for revision in ("before", "after"):
                actual = canonical_rows(scan["source_evidence"][revision])
                counts = extraction_counts(record["expected"][revision + "_ir"], actual)
                case_counts.update(counts)
                case_counts["revisions"] += 1
                revisions[revision] = {"counts": counts, "actual_ir": actual}
            quality = scan["quality"]
            case.update(
                {
                    "status": "COMPLETED",
                    "verdict": verdict,
                    "expected_policy_verdict": record["expected"]["preliminary_verdict"],
                    "policy_verdict_match": verdict == record["expected"]["preliminary_verdict"],
                    "quality": quality,
                    "diagnostics": scan["diagnostics"],
                    "source_evidence": scan["source_evidence"],
                    "extraction": revisions,
                    "risk_result": scan["risk_result"],
                    "scan_id": scan["scan_id"],
                    "analyzer_version": scan["analyzer_version"],
                    "analyzer_config_hash": scan["analyzer_config_hash"],
                }
            )
            observations.append(
                DecisionObservation(
                    record["id"],
                    label_for(record),
                    verdict,
                    reason_codes=tuple(scan["reason_codes"]),
                )
            )
            totals.update(case_counts)
            coverage.append(quality["coverage_ratio"])
            confidences[quality["confidence"]] += 1
            diagnostics.update({item["code"] for item in scan["diagnostics"]})
        except Exception as error:
            # Do not copy arbitrary exception text, paths, or HTTP response bodies.
            unsupported = "UNSUPPORTED_FRAMEWORK" in str(error)
            status = "UNSUPPORTED" if unsupported else "FAILED"
            observations.append(
                DecisionObservation(
                    record["id"], label_for(record), None, status, (type(error).__name__,)
                )
            )
            case.update({"status": status, "error_type": type(error).__name__})
        case["runtime_seconds"] = round(time.perf_counter() - started, 4)
        cases.append(case)
        print(f"source {record['id']}: {case['status']}", file=sys.stderr, flush=True)

    def ratio(numerator, denominator):
        return totals[numerator] / totals[denominator] if totals[denominator] else None

    return {
        "mode": "SOURCE_TO_VERDICT",
        "scope": "Authored parser fragments in real Git pairs; no builds, runtime confirmation, or real-world accuracy claim",
        "label_status": "PROVISIONAL",
        "count": len(records),
        "decision_metrics": decision_metrics(observations),
        "extraction_metrics": {
            "aggregation": "Micro counts across successfully analyzed before/after revisions; empty denominators are null",
            "counts": dict(totals),
            "endpoint_extraction_accuracy": ratio("matched_routes", "route_union"),
            "authorization_extraction_accuracy": ratio("matched_authorization", "route_union"),
            "sensitivity_accuracy": ratio("matched_sensitivity", "resource_union"),
            "canonical_ir_exact_match": ratio("canonical_ir_exact_match", "revisions"),
        },
        "extraction_coverage": sum(coverage) / len(coverage) if coverage else None,
        "coverage_source": "Observed platform quality from real analyzer evidence",
        "confidence_counts": dict(confidences),
        "diagnostic_case_counts": dict(diagnostics),
        "cases": cases,
    }
