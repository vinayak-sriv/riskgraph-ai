import csv
import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools/labeling"))
import labeling  # noqa: E402
from labeling import Refused  # noqa: E402

REPO = "https://github.com/example/app.git"


def entity(i, name, group="example/app", split="development"):
    return {
        "id": f"sr-{i:016x}",
        "repository": REPO,
        "repository_group": group,
        "commit": "a" * 40,
        "source_path": f"src/{name}.java",
        "class_name": name,
        "package": "com.example",
        "fields": [{"name": "id", "type": "Long"}],
        "split": split,
    }


def mutation(i=1):
    return {
        "id": f"pp-{i:016x}",
        "kind": "MUTATION",
        "repository": REPO,
        "repository_group": "example/app",
        "license_spdx": "MIT",
        "base_commit": "a" * 40,
        "head_commit": "a" * 40,
        "changed_files": ["A.java"],
        "split": "development",
        "selected_by": "pr-pilot-selection-v1",
        "selected_at": "2026-11-28",
        "mutation": {
            "operator": "remove-preauthorize",
            "target_file": "A.java",
            "patch_sha256": "0" * 64,
        },
    }


def write_manifest(tmp_path, records, experiment="sensitivity", groups=None):
    records_path = tmp_path / "records.jsonl"
    records_path.write_text("".join(json.dumps(r) + "\n" for r in records), newline="\n")
    selection = {
        "schema_version": "1.0.0",
        "experiment": experiment,
        "protocol_version": "v1",
        "created_at": "2026-11-28",
        "seed": 7,
        "repository_groups": groups or {"example/app": "development"},
        "parameters": {
            "date_window": {"from": "2025-01-01", "to": "2026-11-01"},
            "strata": [{"name": "other", "rule": "all", "population": 10, "sampled": 1}],
        },
        "records_sha256": hashlib.sha256(records_path.read_bytes()).hexdigest(),
    }
    selection_path = tmp_path / "selection.json"
    selection_path.write_text(json.dumps(selection))
    return records_path, selection_path


def fill(sheet, answers, attest="NO"):
    rows = list(csv.DictReader(sheet.open(newline="")))
    for row in rows:
        row["label"], row["saw_tool_output"] = answers[row["record_id"]], attest
    with sheet.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def two_sheets(tmp_path, answers_a, answers_b):
    records = [entity(i, n) for i, n in enumerate(["Owner", "Pet", "Account", "Vet"])]
    paths = write_manifest(tmp_path, records)
    a = labeling.sheets(*paths, "anushka", tmp_path / "a")
    b = labeling.sheets(*paths, "sanidhya", tmp_path / "b")
    ids = [r["id"] for r in records]
    fill(a, dict(zip(ids, answers_a, strict=True)))
    fill(b, dict(zip(ids, answers_b, strict=True)))
    return a, b, ids


def test_round_trip_and_disagreements(tmp_path):
    a, b, ids = two_sheets(
        tmp_path,
        ["SENSITIVE", "ORDINARY", "INSUFFICIENT_CONTEXT", "ORDINARY"],
        ["sensitive", "ORDINARY", "SENSITIVE", "ORDINARY"],
    )
    labels, quarantined, errors = labeling.collect([a, b], "2026-11-28", "1.0")
    assert errors == [] and quarantined == [] and len(labels) == 8
    summary, disagreements = labeling.agree(labels)
    assert summary["raw_agreement"] == 0.75
    assert "https://github.com/example/app/blob/" + "a" * 40 + "/src/Owner.java" in a.read_text()
    assert [d["record_id"] for d in disagreements] == [ids[2]]


def test_regenerating_a_sheet_never_erases_answers(tmp_path):
    records_path, selection_path = write_manifest(tmp_path, [entity(1, "Owner")])
    sheet = labeling.sheets(records_path, selection_path, "x", tmp_path)
    fill(sheet, {entity(1, "Owner")["id"]: "SENSITIVE"})
    before = sheet.read_bytes()
    with pytest.raises(Refused, match="overwrite"):
        labeling.sheets(records_path, selection_path, "x", tmp_path)
    assert sheet.read_bytes() == before


def test_attestation_is_required_and_exposure_is_quarantined(tmp_path):
    records_path, selection_path = write_manifest(tmp_path, [entity(1, "Owner")])
    rid = entity(1, "Owner")["id"]
    sheet = labeling.sheets(records_path, selection_path, "x", tmp_path)
    for blank_or_bad in ("", "true", "maybe"):
        fill(sheet, {rid: "SENSITIVE"}, attest=blank_or_bad)
        labels, quarantined, errors = labeling.collect([sheet], "2026-11-28", "1.0")
        assert labels == [] and errors
    fill(sheet, {rid: "SENSITIVE"}, attest="YES")
    labels, quarantined, errors = labeling.collect([sheet], "2026-11-28", "1.0")
    assert labels == [] and errors == [] and quarantined[0]["record_id"] == rid


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda r: r[0].update(final_verdict="BLOCK"), "Additional properties"),
        (lambda r: r.append(dict(r[0])), "Duplicate record id"),
        (lambda r: r[0].update(split="final"), "differs from its group"),
        (lambda r: r[0].update(repository_group="unknown/app"), "has no split"),
    ],
)
def test_manifest_problems_are_refused(tmp_path, change, message):
    records = [entity(1, "Owner")]
    change(records)
    with pytest.raises(Refused, match=message):
        labeling.sheets(*write_manifest(tmp_path, records), "x", tmp_path)


def test_manifest_must_match_its_selection_hash(tmp_path):
    records_path, selection_path = write_manifest(tmp_path, [entity(1, "Owner")])
    records_path.write_text(records_path.read_text() + "\n\n", newline="\n")
    with pytest.raises(Refused, match="hash"):
        labeling.sheets(records_path, selection_path, "x", tmp_path)


def test_mutation_patches_must_exist_and_match(tmp_path, monkeypatch):
    monkeypatch.setattr(labeling, "PILOT", tmp_path / "pilot")
    monkeypatch.setattr(labeling, "ROOT", tmp_path)
    record = mutation()
    paths = write_manifest(tmp_path, [record], experiment="pr-pilot")
    with pytest.raises(Refused, match="patch missing"):
        labeling.sheets(*paths, "x", tmp_path / "out")
    patch = tmp_path / "pilot/patches" / f"{record['id']}.patch"
    patch.parent.mkdir(parents=True)
    patch.write_text("diff\n", newline="\n")
    with pytest.raises(Refused, match="SHA-256"):
        labeling.sheets(*paths, "x", tmp_path / "out")
    record["mutation"]["patch_sha256"] = hashlib.sha256(patch.read_bytes()).hexdigest()
    paths = write_manifest(tmp_path, [record], experiment="pr-pilot")
    text = labeling.sheets(*paths, "x", tmp_path / "out").read_text()
    assert "remove-preauthorize" not in text and "patches/pp-" in text


def test_bad_dates_and_empty_guide_version_are_rejected(tmp_path):
    records_path, selection_path = write_manifest(tmp_path, [entity(1, "Owner")])
    sheet = labeling.sheets(records_path, selection_path, "x", tmp_path)
    fill(sheet, {entity(1, "Owner")["id"]: "SENSITIVE"})
    assert labeling.collect([sheet], "not-a-date", "1.0")[2]
    assert labeling.collect([sheet], "2026-11-28", "")[2]


def test_agreement_refuses_duplicates_and_mixed_experiments(tmp_path):
    a, b, _ = two_sheets(tmp_path, ["ORDINARY"] * 4, ["ORDINARY"] * 4)
    labels, _, _ = labeling.collect([a, b], "2026-11-28", "1.0")
    with pytest.raises(Refused, match="Duplicate"):
        labeling.agree([*labels, {**labels[0], "label": "SENSITIVE"}])
    other = {
        "record_id": "pp-" + "2" * 16,
        "labeller": "anushka",
        "label": "NEGATIVE",
        "labelled_at": "2026-11-28",
        "saw_tool_output": False,
        "guide_version": "1.0",
    }
    with pytest.raises(Refused, match="mix"):
        labeling.agree([*labels, other])


def test_constant_labels_leave_kappa_undefined(tmp_path):
    a, b, _ = two_sheets(tmp_path, ["ORDINARY"] * 4, ["ORDINARY"] * 4)
    labels, _, _ = labeling.collect([a, b], "2026-11-28", "1.0")
    summary, _ = labeling.agree(labels)
    assert summary["raw_agreement"] == 1.0
    assert summary["cohen_kappa"] is None and "Undefined" in summary["cohen_kappa_note"]


def test_kappa_known_values():
    assert labeling.cohen_kappa(["A", "B"], ["A", "B"]) == 1.0
    assert labeling.cohen_kappa(["A", "A", "B", "B"], ["A", "B", "A", "B"]) == 0.0
    assert labeling.cohen_kappa(["A", "A"], ["A", "A"]) is None


def test_one_repository_cannot_sit_in_two_groups_or_splits(tmp_path):
    dev = entity(1, "Owner", group="example/app", split="development")
    final = {
        **entity(2, "Pet", group="example-copy/app", split="final"),
        "repository": REPO.upper(),
    }
    groups = {"example/app": "development", "example-copy/app": "final"}
    with pytest.raises(Refused, match="several groups"):
        labeling.sheets(*write_manifest(tmp_path, [dev, final], groups=groups), "x", tmp_path)


def test_same_entity_under_two_ids_is_refused(tmp_path):
    first = entity(1, "Owner")
    again = {**entity(2, "Owner"), "commit": "b" * 40}
    with pytest.raises(Refused, match="several ids"):
        labeling.sheets(*write_manifest(tmp_path, [first, again]), "x", tmp_path)


def test_conflicting_attestations_for_one_record_are_all_rejected(tmp_path):
    records_path, selection_path = write_manifest(tmp_path, [entity(1, "Owner")])
    sheet = labeling.sheets(records_path, selection_path, "x", tmp_path)
    fill(sheet, {entity(1, "Owner")["id"]: "SENSITIVE"}, attest="NO")
    rows = list(csv.DictReader(sheet.open(newline="")))
    with sheet.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, rows[0].keys())
        writer.writeheader()
        writer.writerows([rows[0], {**rows[0], "saw_tool_output": "YES"}])
    labels, quarantined, errors = labeling.collect([sheet], "2026-11-28", "1.0")
    assert labels == [] and quarantined == []
    assert any("more than once" in e for e in errors)


def test_sample_split_assignment_is_seeded_and_by_group():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools/labeling"))
    from sample import FIELD, assign_splits

    groups = ["a", "b", "c", "d", "e", "f", "g"]
    first, second = assign_splits(groups, 20261128), assign_splits(groups, 20261128)
    assert first == second and set(first) == set(groups)
    assert sorted(first.values()).count("development") == 4
    assert FIELD.match("    private String telephone;").groups() == ("String", "telephone")
    assert FIELD.match('    @Column(name = "pin") private String pin;').groups() == (
        "String",
        "pin",
    )
    assert FIELD.match("    public String getTelephone() {") is None
