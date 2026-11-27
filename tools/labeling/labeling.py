"""Blank review sheets, label collection and agreement for the human labelling pilots.

Sheets carry only what a labeller needs to read the source. Anything that looks
like tool output is refused, and mutation operator names are hidden so the
sheet does not suggest an answer.

  python tools/labeling/labeling.py sheets MANIFEST.jsonl --labeller NAME --out DIR
  python tools/labeling/labeling.py collect SHEET.csv [...] --out LABELS.jsonl
  python tools/labeling/labeling.py agree LABELS.jsonl --out DISAGREEMENTS.csv
"""

import argparse
import csv
import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
KINDS = {
    "pp-": dict(
        name="pr-pilot",
        label_schema=ROOT / "datasets/pr-pilot/label.schema.json",
        context=lambda r: dict(
            repository=r["repository"],
            base_commit=r["base_commit"],
            head_commit=r["head_commit"],
            changed_files=" ".join(r["changed_files"]),
            patch=f"datasets/pr-pilot/patches/{r['id']}.patch" if "mutation" in r else "",
        ),
        extra=["method_security_active", "evidence_level"],
    ),
    "sr-": dict(
        name="sensitivity",
        label_schema=ROOT / "experiments/sensitivity-classifier/label.schema.json",
        context=lambda r: dict(
            class_name=r["class_name"],
            package=r["package"],
            fields="; ".join(f"{f['name']}: {f['type']}" for f in r["fields"]),
            source=f"{r['repository']} @ {r['commit'][:12]} {r['source_path']}",
        ),
        extra=[],
    ),
}
# Keys that would leak tool output or a hint into a labelling sheet.
FORBIDDEN = {
    "verdict",
    "risk",
    "prediction",
    "predicted",
    "expected",
    "score",
    "sensitivity",
    "label",
}
LABEL_COLUMNS = ["label", "notes"]


def kind_of(record_id):
    for prefix, kind in KINDS.items():
        if record_id.startswith(prefix):
            return kind
    raise ValueError(f"Unknown record id prefix: {record_id}")


def sheets(manifest, labeller, out):
    records = [
        json.loads(line) for line in Path(manifest).read_text(encoding="utf-8").splitlines() if line
    ]
    leaked = FORBIDDEN & {key for record in records for key in record}
    if leaked:
        sys.exit(f"Refusing: manifest carries tool-output keys {sorted(leaked)}")
    kinds = {kind_of(r["id"])["name"] for r in records}
    if len(kinds) != 1:
        sys.exit(f"Refusing: manifest mixes record kinds {sorted(kinds)}")
    kind = kind_of(records[0]["id"])
    # Each labeller gets their own fixed order, so neither sees the other's sequence.
    seed = int(hashlib.sha256(f"{kind['name']}:{labeller}".encode()).hexdigest()[:16], 16)
    random.Random(seed).shuffle(records)  # noqa: S311 - presentation order, not security
    rows = [{"record_id": r["id"], **kind["context"](r)} for r in records]
    columns = [*rows[0], "labeller", *LABEL_COLUMNS, *kind["extra"]]
    path = Path(out) / f"{kind['name']}-{labeller}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, columns)
        writer.writeheader()
        writer.writerows({**row, "labeller": labeller} for row in rows)
    return path


def collect(sheet_paths, labelled_at, guide_version):
    labels, errors = [], []
    for sheet in sheet_paths:
        with open(sheet, newline="", encoding="utf-8") as handle:
            for line, row in enumerate(csv.DictReader(handle), start=2):
                kind = kind_of(row["record_id"])
                label = {
                    "record_id": row["record_id"],
                    "labeller": row["labeller"],
                    "label": row["label"].strip().upper(),
                    "labelled_at": labelled_at,
                    "saw_tool_output": False,
                    "guide_version": guide_version,
                }
                if row.get("notes", "").strip():
                    label["notes"] = row["notes"].strip()
                for key in kind["extra"]:
                    if row.get(key, "").strip():
                        label[key] = row[key].strip().upper()
                schema = json.loads(kind["label_schema"].read_text(encoding="utf-8"))
                problems = [e.message for e in Draft202012Validator(schema).iter_errors(label)]
                if problems:
                    errors.append(f"{sheet}:{line}: {'; '.join(problems)}")
                else:
                    labels.append(label)
    pairs = Counter((label["record_id"], label["labeller"]) for label in labels)
    errors += [f"Duplicate label: {record} by {who}" for (record, who), n in pairs.items() if n > 1]
    return labels, errors


def cohen_kappa(a, b):
    n = len(a)
    if not n:
        return None
    observed = sum(x == y for x, y in zip(a, b, strict=True)) / n
    ca, cb = Counter(a), Counter(b)
    expected = sum(ca[k] * cb[k] for k in ca) / (n * n)
    return 1.0 if expected == 1 else (observed - expected) / (1 - expected)


def agree(labels):
    by_record = defaultdict(dict)
    for label in labels:
        by_record[label["record_id"]][label["labeller"]] = label["label"]
    labellers = sorted({who for votes in by_record.values() for who in votes})
    if len(labellers) != 2:
        sys.exit(f"Agreement needs exactly two labellers, found {labellers}")
    both = {r: v for r, v in by_record.items() if len(v) == 2}
    a = [both[r][labellers[0]] for r in sorted(both)]
    b = [both[r][labellers[1]] for r in sorted(both)]
    disagreements = [
        {
            "record_id": r,
            labellers[0]: v[labellers[0]],
            labellers[1]: v[labellers[1]],
            "resolution": "",
            "resolved_by": "",
        }
        for r, v in sorted(both.items())
        if v[labellers[0]] != v[labellers[1]]
    ]
    summary = dict(
        labellers=labellers,
        records_labelled_by_both=len(both),
        records_missing_a_label=len(by_record) - len(both),
        raw_agreement=(len(both) - len(disagreements)) / len(both) if both else None,
        cohen_kappa=cohen_kappa(a, b),
    )
    return summary, disagreements


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("sheets")
    s.add_argument("manifest")
    s.add_argument("--labeller", required=True)
    s.add_argument("--out", required=True)
    c = sub.add_parser("collect")
    c.add_argument("sheets", nargs="+")
    c.add_argument("--out", required=True)
    c.add_argument("--labelled-at", required=True, help="YYYY-MM-DD")
    c.add_argument("--guide-version", required=True)
    g = sub.add_parser("agree")
    g.add_argument("labels")
    g.add_argument("--out", required=True)
    args = parser.parse_args()
    if args.command == "sheets":
        print(sheets(args.manifest, args.labeller, args.out))
    elif args.command == "collect":
        labels, errors = collect(args.sheets, args.labelled_at, args.guide_version)
        if errors:
            sys.exit("\n".join(errors))
        Path(args.out).write_text(
            "".join(json.dumps(label, sort_keys=True) + "\n" for label in labels), encoding="utf-8"
        )
        print(f"{len(labels)} labels written to {args.out}")
    else:
        labels = [
            json.loads(line)
            for line in Path(args.labels).read_text(encoding="utf-8").splitlines()
            if line
        ]
        summary, disagreements = agree(labels)
        with open(args.out, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(
                handle, ["record_id", *summary["labellers"], "resolution", "resolved_by"]
            )
            writer.writeheader()
            writer.writerows(disagreements)
        print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
