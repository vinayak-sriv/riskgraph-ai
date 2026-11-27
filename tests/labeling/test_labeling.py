import csv
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools/labeling"))
import labeling  # noqa: E402

ENTITY = {
    "repository": "https://github.com/example/app.git",
    "repository_group": "example/app",
    "commit": "a" * 40,
    "source_path": "src/Owner.java",
    "package": "com.example",
    "split": "development",
}


def manifest(tmp_path, records):
    path = tmp_path / "manifest.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    return path


def entity(i, name):
    return {
        **ENTITY,
        "id": f"sr-{i:016x}",
        "class_name": name,
        "fields": [{"name": "id", "type": "Long"}],
    }


def fill(sheet, answers):
    rows = list(csv.DictReader(sheet.open()))
    for row in rows:
        row["label"] = answers[row["record_id"]]
    with sheet.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def test_sheets_collect_agree_round_trip(tmp_path):
    records = [entity(i, n) for i, n in enumerate(["Owner", "Pet", "Account", "Vet"])]
    path = manifest(tmp_path, records)
    a = labeling.sheets(path, "anushka", tmp_path)
    b = labeling.sheets(path, "sanidhya", tmp_path)
    ids = [r["id"] for r in records]
    fill(
        a,
        dict(zip(ids, ["SENSITIVE", "ORDINARY", "INSUFFICIENT_CONTEXT", "ORDINARY"], strict=True)),
    )
    fill(b, dict(zip(ids, ["sensitive", "ORDINARY", "SENSITIVE", "ORDINARY"], strict=True)))
    labels, errors = labeling.collect([a, b], "2026-11-28", "1.0")
    assert errors == [] and len(labels) == 8
    assert all(label["saw_tool_output"] is False for label in labels)
    summary, disagreements = labeling.agree(labels)
    assert summary["records_labelled_by_both"] == 4
    assert summary["raw_agreement"] == 0.75
    assert [d["record_id"] for d in disagreements] == [ids[2]]
    assert -1 <= summary["cohen_kappa"] <= 1


def test_sheet_hides_answers_and_leaks(tmp_path):
    with pytest.raises(SystemExit):
        labeling.sheets(
            manifest(tmp_path, [{**entity(1, "Owner"), "prediction": "SENSITIVE"}]), "x", tmp_path
        )
    mutation = {
        "id": "pp-" + "1" * 16,
        "kind": "MUTATION",
        "repository": ENTITY["repository"],
        "repository_group": "example/app",
        "license_spdx": "MIT",
        "base_commit": "a" * 40,
        "head_commit": "a" * 40,
        "changed_files": ["A.java"],
        "split": "final",
        "selected_by": "v1",
        "selected_at": "2026-11-28",
        "mutation": {
            "operator": "remove-preauthorize",
            "target_file": "A.java",
            "patch_sha256": "0" * 64,
        },
    }
    text = labeling.sheets(manifest(tmp_path, [mutation]), "x", tmp_path).read_text()
    assert "remove-preauthorize" not in text and "patches/pp-" in text


def test_blank_or_unknown_labels_are_rejected(tmp_path):
    sheet = labeling.sheets(manifest(tmp_path, [entity(1, "Owner")]), "x", tmp_path)
    _, errors = labeling.collect([sheet], "2026-11-28", "1.0")
    assert errors
    fill(sheet, {"sr-" + f"{1:016x}": "MAYBE"})
    _, errors = labeling.collect([sheet], "2026-11-28", "1.0")
    assert errors


def test_kappa_known_values():
    assert labeling.cohen_kappa(["A", "B"], ["A", "B"]) == 1.0
    assert labeling.cohen_kappa(["A", "A", "B", "B"], ["A", "B", "A", "B"]) == 0.0
