"""Plan and evaluate the frozen, human-labeled development pilot through /analyses.

Planning is offline. Execution requires completed blind reviews and never runs
target builds, HTTP security probes, or the held-out final split.
"""

import argparse
import csv
import hashlib
import json
import os
import re
import subprocess
import urllib.error
from collections import Counter
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from tools.dev.platform_session import PlatformRequestError, PlatformSession
from tools.evaluation.decision_metrics import DecisionObservation, decision_metrics
from tools.evaluation.provenance import evaluation_provenance

ROOT = Path(__file__).resolve().parents[2]
REVIEWED_MATERIALS_COMMIT = "7829283e22dca7a3be603ce16244cb85c7ab6d13"
FROZEN_HASHES = {
    "records.jsonl": "cb435e8ab12a5480eb78b53ebbd868cfc0e9fb1890852957f088aa47037747dd",
    "selection.json": "c8772b174dcf5197526d5beb35a5c42216ab193d345f46f7202eadee23fc941c",
}
REFERENCE_LABELS = (
    "POSITIVE",
    "NEGATIVE",
    "AUTHENTICATED_WEAKENING",
    "OUT_OF_SCOPE",
    "INSUFFICIENT_CONTEXT",
)
MATERIAL_FILES = (
    "datasets/pr-pilot/LABELING_GUIDE.md",
    "datasets/pr-pilot/label.schema.json",
    "datasets/pr-pilot/record.schema.json",
    "datasets/pr-pilot/sheets/HOW_TO_LABEL.md",
    "datasets/pr-pilot/sheets/LABELLER_EXPOSURE.md",
    "experiments/sensitivity-classifier/LABELING_GUIDE.md",
    "experiments/sensitivity-classifier/EVALUATION_PLAN.md",
)
CONFIGURATION_CODES = {
    "REPOSITORY_NOT_ALLOWED",
    "REPOSITORY_NOT_FOUND",
    "NOT_A_GIT_REPOSITORY",
    "INVALID_COMMIT",
    "INVALID_REQUEST",
    "INVALID_FRAMEWORK_CONFIG",
    "PYTHON_ANALYZER_NOT_CONFIGURED",
}
INTEGRITY_CODES = {
    "PROVENANCE_MISMATCH",
    "CONTRACT_VALIDATION_FAILED",
    "CONTRACT_VIOLATION",
    "INVALID_DEPENDENCY_RESPONSE",
    "DEPENDENCY_RESPONSE_TOO_LARGE",
}


class EvaluationIntegrityError(ValueError):
    """Abort: the observed result cannot be attributed to the requested evidence."""


class EvaluationPreflightError(ValueError):
    """Abort: configuration does not permit a valid evaluation run."""


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def jsonl(path):
    return [
        json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line
    ]


def validate(schema_path, value):
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(value)


def git(repo, *args):
    return (
        subprocess.check_output(["git", "-C", str(repo), *args], timeout=30).decode("utf-8").strip()
    )


def configured_roots(explicit=None):
    if explicit:
        values = explicit
    else:
        configured = os.environ.get("RISKGRAPH_ALLOWED_REPOSITORY_ROOTS")
        values = (
            configured.split(os.pathsep) if configured is not None else [ROOT / "samples/generated"]
        )
    try:
        roots = [Path(value).resolve(strict=True) for value in values if str(value).strip()]
    except OSError as error:
        raise EvaluationPreflightError("An allowed repository root does not exist") from error
    if not roots or any(not root.is_dir() for root in roots):
        raise EvaluationPreflightError(
            "Configure existing native repository roots before evaluation"
        )
    return roots


def repository_preflight(requests, allowed_roots=None):
    roots = configured_roots(allowed_roots)
    denied = []
    for rid, request in requests.items():
        repo = Path(request["repository_path"]).resolve(strict=True)
        if not repo.is_dir() or not any(repo.is_relative_to(root) for root in roots):
            denied.append(rid)
    return {
        "status": "BLOCKED" if denied else "PASSED",
        "allowed_roots": [str(root) for root in roots],
        "denied_record_ids": sorted(denied),
        "scope": "Native filesystem preflight; these roots must match both running services. No runtime configuration is changed or inferred from a remote service.",
    }


def materials_snapshot(root):
    root = Path(root)
    files = {name: digest(root / name) for name in MATERIAL_FILES}
    exposure = root / "datasets/pr-pilot/sheets/LABELLER_EXPOSURE.md"
    return {
        "selection_freeze_commit": REVIEWED_MATERIALS_COMMIT,
        "materials_head": git(root, "rev-parse", "HEAD"),
        "materials_working_tree_dirty": bool(
            git(root, "status", "--porcelain", "--untracked-files=no")
        ),
        "files_sha256": files,
        "labeller_exposure": {
            "path": exposure.relative_to(root).as_posix(),
            "sha256": files[exposure.relative_to(root).as_posix()],
            "contents": exposure.read_text(encoding="utf-8"),
        },
    }


def load_pilot(materials_root, clones_root):
    """Verify frozen identities and prepare development requests, without scanning."""
    materials_root, clones_root = Path(materials_root), Path(clones_root).resolve()
    dataset = materials_root / "datasets/pr-pilot"
    for name, expected in FROZEN_HASHES.items():
        if digest(dataset / "samples" / name) != expected:
            raise ValueError(f"Frozen {name} changed; review the replacement before evaluation")
    selection = json.loads((dataset / "samples/selection.json").read_text(encoding="utf-8"))
    validate(materials_root / "tools/labeling/selection.schema.json", selection)
    records = jsonl(dataset / "samples/records.jsonl")
    eligibility = json.loads((dataset / "eligibility/eligibility.json").read_text(encoding="utf-8"))
    repos = {r["repository"]: r for r in eligibility["repositories"]}
    ids, identities, requests = set(), set(), {}
    repository_groups = {}
    for record in records:
        validate(dataset / "record.schema.json", record)
        identity = (record["repository"], record["base_commit"], record["head_commit"])
        if record["id"] in ids or identity in identities:
            raise ValueError("Duplicate pilot identity")
        ids.add(record["id"])
        identities.add(identity)
        group = record["repository_group"]
        canonical_repo = record["repository"].lower().removesuffix(".git")
        if repository_groups.setdefault(canonical_repo, group) != group:
            raise ValueError("A repository appears in multiple families")
        if selection["repository_groups"].get(group) != record["split"]:
            raise ValueError("Record split differs from its repository group")
        if record["kind"] != "MINED_COMMIT":
            raise ValueError("This pilot revision supports mined commit pairs only")
        # Do not prepare analysis requests for the final split.
        if record["split"] != "development":
            continue
        info = repos[record["repository"]]
        if info["family"] != group or not re.fullmatch(r"[A-Za-z0-9_.-]+", info["clone"]):
            raise ValueError("Invalid clone registration")
        repo = (clones_root / info["clone"]).resolve()
        if not repo.is_relative_to(clones_root) or repo == clones_root:
            raise ValueError("Clone resolves outside the registered clone root")
        if git(repo, "config", "--get", "remote.origin.url") != record["repository"]:
            raise ValueError("Registered clone origin differs from the selected repository")
        for sha in (record["base_commit"], record["head_commit"]):
            if git(repo, "cat-file", "-t", sha) != "commit":
                raise ValueError("Selected source identity is not a commit")
        if git(repo, "rev-parse", record["head_commit"] + "^1") != record["base_commit"]:
            raise ValueError("Selected base is not the head's first parent")
        requests[record["id"]] = {
            "repository_path": str(repo),
            "old_commit": record["base_commit"],
            "new_commit": record["head_commit"],
        }
    return records, requests


def references(records, label_path, schema_path, reviewers, resolutions_path=None):
    """Use two blind votes or an explicit adjudication; never infer a reference label."""
    if len(reviewers) != 2 or len(set(reviewers)) != 2:
        raise ValueError("Exactly two distinct reviewers are required")
    ids = {r["id"] for r in records}
    votes, exposed = {}, set()
    if label_path:
        for label in jsonl(label_path):
            validate(Path(schema_path), label)
            pair = (label["record_id"], label["labeller"])
            if pair[0] not in ids or pair[1] not in reviewers or pair in votes:
                raise ValueError("Unknown or duplicate reviewer/record label")
            if label["label"] not in REFERENCE_LABELS:
                raise ValueError("Unsupported reference label")
            votes[pair] = label["label"]
        quarantine = Path(str(label_path) + ".quarantined.jsonl")
        if quarantine.exists():
            for row in jsonl(quarantine):
                if row["record_id"] not in ids or row["labeller"] not in reviewers:
                    raise ValueError("Unknown quarantined review")
                exposed.add(row["record_id"])
    resolutions = {}
    if resolutions_path:
        with Path(resolutions_path).open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                rid = row["record_id"]
                if rid not in ids or rid in resolutions:
                    raise ValueError("Unknown or duplicate adjudication")
                if not row.get("resolution", "").strip():
                    continue
                resolution = row["resolution"].strip().upper()
                if resolution not in REFERENCE_LABELS or not row.get("resolved_by", "").strip():
                    raise ValueError("Adjudication requires a valid label and named resolver")
                if any(row.get(who) != votes.get((rid, who)) for who in reviewers):
                    raise ValueError("Adjudication does not match the original votes")
                if any((rid, who) not in votes for who in reviewers):
                    raise ValueError("Adjudication requires both original reviews")
                if votes[(rid, reviewers[0])] == votes[(rid, reviewers[1])]:
                    raise ValueError("Adjudication cannot override two agreeing reviewers")
                resolutions[rid] = resolution
    result = {}
    for rid in ids:
        a, b = (votes.get((rid, who)) for who in reviewers)
        if rid in exposed:
            result[rid] = "EXPOSED"
        elif a is None or b is None:
            result[rid] = "MISSING_REVIEW"
        elif rid in resolutions:
            result[rid] = resolutions[rid]
        elif a == b:
            result[rid] = a
        else:
            result[rid] = "UNRESOLVED_DISAGREEMENT"
    return result


def evaluate_development(records, requests, reference, session=None, *, allowed_roots=None):
    development = [r for r in records if r["split"] == "development"]
    selected_ids = {r["id"] for r in development}
    if set(requests) != selected_ids:
        raise ValueError("Requests must cover exactly the development split")
    if any(reference[rid] in ("MISSING_REVIEW", "UNRESOLVED_DISAGREEMENT") for rid in selected_ids):
        raise ValueError("Complete both blind reviews and resolve disagreements before scanning")
    if any(reference[rid] not in (*REFERENCE_LABELS, "EXPOSED") for rid in selected_ids):
        raise ValueError("Unknown reference category")
    preflight = repository_preflight(requests, allowed_roots)
    if preflight["status"] != "PASSED":
        raise EvaluationPreflightError(
            "Selected repositories are outside the allowed roots; no scan was sent"
        )
    session = session if session is not None else PlatformSession()
    observations, cases = [], []
    for record in development:
        rid = record["id"]
        label = reference[rid]
        case = {"record_id": rid, "reference_label": label, "request": requests[rid]}
        if label == "EXPOSED":
            cases.append({**case, "status": "NOT_RUN_EXPOSED"})
            continue
        try:
            scan = session.call("/analyses", requests[rid])
        except (
            PlatformRequestError,
            urllib.error.URLError,
            TimeoutError,
            ConnectionError,
        ) as error:
            code = error.code if isinstance(error, PlatformRequestError) else None
            if code in INTEGRITY_CODES:
                raise EvaluationIntegrityError(
                    f"Platform reported evaluation integrity error: {code}"
                ) from error
            if (
                code in CONFIGURATION_CODES
                or isinstance(error, urllib.error.HTTPError)
                or isinstance(error, PlatformRequestError)
                and error.http_status in (401, 403)
            ):
                raise EvaluationPreflightError(
                    "Local platform configuration or access failed; evaluation aborted"
                ) from error
            status = "UNSUPPORTED" if code == "UNSUPPORTED_FRAMEWORK" else "FAILED"
            observed = DecisionObservation(
                rid,
                {"NEGATIVE": "BENIGN", "POSITIVE": "POSITIVE"}.get(label, "UNLABELED"),
                None,
                status,
                (code or type(error).__name__,),
            )
            case.update({"status": status, "error_type": type(error).__name__, "error_code": code})
        else:
            # Result integrity/contract errors are fatal, never analyzer outcomes.
            try:
                provenance = scan["provenance"]
                if any(provenance[k] != requests[rid][k] for k in ("old_commit", "new_commit")):
                    raise EvaluationIntegrityError(
                        "Returned commits differ from the selected change"
                    )
                if (
                    Path(provenance["repository_path"]).resolve()
                    != Path(requests[rid]["repository_path"]).resolve()
                ):
                    raise EvaluationIntegrityError(
                        "Returned repository differs from the selected change"
                    )
                scan_status = scan["status"]
                if scan_status not in ("COMPLETE", "DEGRADED"):
                    raise EvaluationIntegrityError("Unknown successful scan status")
                verdict = scan["pre_validation_verdict"]
                observed = DecisionObservation(
                    rid,
                    {"NEGATIVE": "BENIGN", "POSITIVE": "POSITIVE"}.get(label, "UNLABELED"),
                    verdict,
                    reason_codes=tuple(scan["reason_codes"]),
                )
                details = {
                    key: scan[key]
                    for key in (
                        "scan_id",
                        "analyzer_version",
                        "analyzer_config_hash",
                        "quality",
                        "coverage",
                        "diagnostics",
                        "source_evidence",
                        "risk_result",
                    )
                }
            except (KeyError, TypeError, ValueError) as error:
                if isinstance(error, EvaluationIntegrityError):
                    raise
                raise EvaluationIntegrityError(
                    "Malformed scan result; evaluation aborted"
                ) from error
            case.update(
                {"status": "COMPLETED", "scan_status": scan_status, "verdict": verdict, **details}
            )
        observations.append(observed)
        cases.append(case)
    # The shared binary reporter receives eligible references only. Other known
    # reference categories stay explicit below rather than being called unlabeled.
    metrics = decision_metrics([o for o in observations if o.label != "UNLABELED"])
    if not any(o.label == "POSITIVE" and o.status == "COMPLETED" for o in observations):
        for key in ("block_metrics", "review_or_block_metrics"):
            metrics[key]["F1"] = None
    return {
        "mode": "HUMAN_LABELED_DEVELOPMENT_PILOT",
        "decision_stage": "pre_validation_verdict; static analysis, no runtime confirmation",
        "selected_count": len(development),
        "attempted_count": len(observations),
        "degraded_count": sum(c.get("scan_status") == "DEGRADED" for c in cases),
        "scan_status_counts": dict(Counter(c["scan_status"] for c in cases if "scan_status" in c)),
        "repository_preflight": preflight,
        "excluded_exposure_count": sum(c["status"] == "NOT_RUN_EXPOSED" for c in cases),
        "reference_counts": dict(Counter(c["reference_label"] for c in cases)),
        "outcome_counts": dict(Counter(c["status"] for c in cases)),
        "outcomes_by_reference_label": {
            label: dict(
                Counter(
                    c.get("verdict", c["status"]) for c in cases if c["reference_label"] == label
                )
            )
            for label in (*REFERENCE_LABELS, "EXPOSED")
        },
        "decision_metrics": metrics,
        "metric_note": "Only agreed/adjudicated NEGATIVE and POSITIVE enter binary rates; no positive support means recall and F1 are unavailable",
        "cases": cases,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--materials-root", type=Path, required=True)
    parser.add_argument("--clones-root", type=Path, required=True)
    parser.add_argument("--labels", type=Path)
    parser.add_argument("--resolutions", type=Path)
    parser.add_argument("--reviewers", nargs=2, default=["Sanidhya", "Vinayak"])
    parser.add_argument("--execute", action="store_true")
    parser.add_argument(
        "--allowed-root",
        type=Path,
        action="append",
        help="Native roots matching BOTH services; defaults to the environment or samples/generated",
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Refusing to overwrite an existing evaluation artifact")
    implementation_files = (Path(__file__), ROOT / "tools/dev/platform_session.py")
    implementation_hashes = {str(path): digest(path) for path in implementation_files}
    records, requests = load_pilot(args.materials_root, args.clones_root)
    materials = materials_snapshot(args.materials_root)
    preflight = repository_preflight(requests, args.allowed_root)
    review_files = [p for p in (args.labels, args.resolutions) if p]
    if args.labels and Path(str(args.labels) + ".quarantined.jsonl").exists():
        review_files.append(Path(str(args.labels) + ".quarantined.jsonl"))
    review_hashes = {str(path): digest(path) for path in review_files}
    reference = references(
        records,
        args.labels,
        args.materials_root / "datasets/pr-pilot/label.schema.json",
        args.reviewers,
        args.resolutions,
    )
    result = {
        "mode": "OFFLINE_DEVELOPMENT_PLAN",
        "materials_commit": materials["materials_head"],
        "materials_provenance": materials,
        "repository_preflight": preflight,
        "manifest_hashes": FROZEN_HASHES,
        "reviewers": args.reviewers,
        "development_count": len(requests),
        "final_count_not_scheduled": sum(r["split"] == "final" for r in records),
        "reference_counts": dict(Counter(reference[rid] for rid in requests)),
        "requests": requests,
    }
    if args.execute:
        if not args.labels:
            parser.error("Execution requires the saved blind human labels")
        result["evaluation"] = evaluate_development(
            records, requests, reference, allowed_roots=args.allowed_root
        )
        result["mode"] = "HUMAN_LABELED_DEVELOPMENT_PILOT"
        result["implementation_provenance"] = evaluation_provenance(ROOT, source_mode=True)
    result["adapter_sha256"] = implementation_hashes[str(Path(__file__))]
    result["client_sha256"] = implementation_hashes[str(ROOT / "tools/dev/platform_session.py")]
    result["review_input_sha256"] = review_hashes
    if any(digest(path) != expected for path, expected in review_hashes.items()):
        raise ValueError("Review inputs changed while preparing the report")
    if any(digest(path) != expected for path, expected in implementation_hashes.items()):
        raise EvaluationIntegrityError("Evaluator implementation changed during the run")
    if any(
        digest(args.materials_root / path) != expected
        for path, expected in materials["files_sha256"].items()
    ):
        raise EvaluationIntegrityError("Materials changed while preparing the report")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(result, handle, indent=2, sort_keys=True)
        handle.write("\n")
    print(f"{result['mode']}: {len(requests)} development cases; final split not scheduled")


if __name__ == "__main__":
    main()
