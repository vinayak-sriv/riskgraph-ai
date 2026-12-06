"""Blank review sheets, label collection and agreement for the human labelling pilots.

Sheets are generated only from a record manifest that is bound to a selection
manifest by hash and passes its schema, so tool output cannot reach a sheet.
Mutation operator names are hidden. Labellers attest on the sheet whether they
saw tool output; nothing here assumes it. No command overwrites an existing
file, so completed sheets, labels and adjudications are never lost.

  labeling.py sheets RECORDS.jsonl --selection SELECTION.json --labeller NAME --out DIR
  labeling.py collect SHEET.csv [...] --labelled-at YYYY-MM-DD --guide-version V --out LABELS.jsonl
  labeling.py agree LABELS.jsonl --out DISAGREEMENTS.csv
"""

import argparse
import csv
import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[2]
PILOT = ROOT / "datasets/pr-pilot"
SENSITIVITY = ROOT / "experiments/sensitivity-classifier"
KINDS = {
    "pp-": dict(
        name="pr-pilot",
        record_schema=PILOT / "record.schema.json",
        label_schema=PILOT / "label.schema.json",
        context=lambda r: dict(
            link=f"{r['repository'].removesuffix('.git')}/commit/{r['head_commit']}",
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
        record_schema=SENSITIVITY / "entity-record.schema.json",
        label_schema=SENSITIVITY / "label.schema.json",
        context=lambda r: dict(
            class_name=r["class_name"],
            package=r["package"],
            fields="; ".join(f"{f['name']}: {f['type']}" for f in r["fields"]),
            link=f"{r['repository'].removesuffix('.git')}/blob/{r['commit']}/{r['source_path']}",
        ),
        extra=[],
    ),
}
SELECTION_SCHEMA = Path(__file__).with_name("selection.schema.json")
LABEL_COLUMNS = ["label", "notes", "saw_tool_output"]


class Refused(Exception):
    pass


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def problems(schema_path, value):
    schema = json.loads(Path(schema_path).read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    return [error.message for error in validator.iter_errors(value)]


def kind_of(record_id):
    for prefix, kind in KINDS.items():
        if str(record_id).startswith(prefix):
            return kind
    raise Refused(f"Unknown record id prefix: {record_id}")


def fresh(path):
    path = Path(path)
    if path.exists():
        raise Refused(f"Refusing to overwrite existing file: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def read_jsonl(path):
    return [
        json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line
    ]


def check_manifest(records_path, selection_path):
    """Return validated records, or raise naming every problem found."""
    selection = json.loads(Path(selection_path).read_text(encoding="utf-8"))
    errors = [f"selection: {p}" for p in problems(SELECTION_SCHEMA, selection)]
    if errors:
        raise Refused("\n".join(errors))
    if selection["records_sha256"] != sha256(records_path):
        raise Refused("Record manifest does not match the hash in the selection manifest")
    records = read_jsonl(records_path)
    if not records:
        raise Refused("Record manifest is empty")
    kinds = {kind_of(r.get("id"))["name"] for r in records}
    if kinds != {selection["experiment"]}:
        raise Refused(f"Records {sorted(kinds)} do not match experiment {selection['experiment']}")
    kind = kind_of(records[0]["id"])
    ids = Counter(r["id"] for r in records)
    errors += [f"Duplicate record id: {i}" for i, n in ids.items() if n > 1]
    groups = selection["repository_groups"]
    repo_groups, identities = defaultdict(set), defaultdict(list)
    for r in records:
        repo_groups[canonical_repository(r.get("repository", ""))].add(r.get("repository_group"))
        identities[identity(r)].append(r.get("id"))
    errors += [
        f"Repository {repo} appears under several groups {sorted(map(str, g))}"
        for repo, g in sorted(repo_groups.items())
        if len(g) > 1
    ]
    errors += [
        f"Same {kind['name']} item under several ids: {sorted(ids)}"
        for ids in identities.values()
        if len(ids) > 1
    ]
    for r in records:
        errors += [f"{r['id']}: {p}" for p in problems(kind["record_schema"], r)]
        group = r.get("repository_group")
        if group not in groups:
            errors.append(f"{r['id']}: group {group!r} has no split in the selection manifest")
        elif r.get("split") != groups[group]:
            errors.append(
                f"{r['id']}: split {r.get('split')!r} differs from its group's {groups[group]!r}"
            )
        if "mutation" in r:
            patch = PILOT / "patches" / f"{r['id']}.patch"
            if not patch.is_file():
                errors.append(f"{r['id']}: patch missing at {patch.relative_to(ROOT)}")
            elif sha256(patch) != r["mutation"]["patch_sha256"]:
                errors.append(f"{r['id']}: patch SHA-256 does not match the record")
    if errors:
        raise Refused("\n".join(errors))
    return kind, records


def canonical_repository(url):
    return url.strip().lower().removesuffix("/").removesuffix(".git")


def identity(record):
    """What makes two records the same item, whatever their ids or groups."""
    repo = canonical_repository(record.get("repository", ""))
    if str(record.get("id")).startswith("sr-"):
        # The same class at another commit is still the same entity.
        return ("sr", repo, record.get("source_path"), record.get("class_name"))
    patch = (record.get("mutation") or {}).get("patch_sha256")
    return ("pp", repo, record.get("base_commit"), record.get("head_commit"), patch)


def sheets(records_path, selection_path, labeller, out):
    kind, records = check_manifest(records_path, selection_path)
    path = fresh(Path(out) / f"{kind['name']}-{labeller}.csv")
    # Each labeller gets their own fixed order, so neither sees the other's sequence.
    seed = int(hashlib.sha256(f"{kind['name']}:{labeller}".encode()).hexdigest()[:16], 16)
    random.Random(seed).shuffle(records)  # noqa: S311 - presentation order, not security
    rows = [{"record_id": r["id"], **kind["context"](r), "labeller": labeller} for r in records]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, [*rows[0], *LABEL_COLUMNS, *kind["extra"]], lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(rows)
    return path


def collect(sheet_paths, labelled_at, guide_version):
    """Return (labels, quarantined, errors). Exposed or unattested rows never become labels."""
    labels, quarantined, errors = [], [], []
    rows = []
    for sheet in sheet_paths:
        with open(sheet, newline="", encoding="utf-8") as handle:
            rows += [
                (f"{sheet}:{line}", row) for line, row in enumerate(csv.DictReader(handle), start=2)
            ]
    # Checked on every submitted row, before exposed rows are set aside, so a
    # conflicting YES/NO pair cannot leave one copy eligible.
    submitted = Counter(
        ((row.get("record_id") or "").strip(), (row.get("labeller") or "").strip())
        for _, row in rows
    )
    repeated = {pair for pair, n in submitted.items() if n > 1}
    errors += [f"Submitted more than once: {record} by {who}" for record, who in sorted(repeated)]
    for where, row in rows:
        if ((row.get("record_id") or "").strip(), (row.get("labeller") or "").strip()) in repeated:
            continue
        try:
            kind = kind_of(row.get("record_id"))
        except Refused as error:
            errors.append(f"{where}: {error}")
            continue
        attested = (row.get("saw_tool_output") or "").strip().upper()
        if attested == "YES":
            quarantined.append(
                {
                    "record_id": row["record_id"],
                    "labeller": row.get("labeller", ""),
                    "where": where,
                }
            )
            continue
        if attested != "NO":
            errors.append(f"{where}: saw_tool_output must be YES or NO, got {attested!r}")
            continue
        label = {
            "record_id": row["record_id"],
            "labeller": (row.get("labeller") or "").strip(),
            "label": (row.get("label") or "").strip().upper(),
            "labelled_at": labelled_at,
            "saw_tool_output": False,
            "guide_version": guide_version,
        }
        if (row.get("notes") or "").strip():
            label["notes"] = row["notes"].strip()
        for key in kind["extra"]:
            if (row.get(key) or "").strip():
                label[key] = row[key].strip().upper()
        found = problems(kind["label_schema"], label)
        if found:
            errors.append(f"{where}: {'; '.join(found)}")
        else:
            labels.append(label)
    return labels, quarantined, errors


def duplicate_errors(labels):
    pairs = Counter((label["record_id"], label["labeller"]) for label in labels)
    return [f"Duplicate label: {record} by {who}" for (record, who), n in pairs.items() if n > 1]


def cohen_kappa(a, b):
    """Cohen's kappa, or None when it is undefined (no items, or chance agreement of 1)."""
    n = len(a)
    if not n:
        return None
    observed = sum(x == y for x, y in zip(a, b, strict=True)) / n
    ca, cb = Counter(a), Counter(b)
    expected = sum(ca[k] * cb[k] for k in ca) / (n * n)
    if expected == 1:
        return None
    return (observed - expected) / (1 - expected)


def agree(labels):
    errors = duplicate_errors(labels)
    kinds = set()
    for label in labels:
        try:
            kind = kind_of(label.get("record_id"))
        except Refused as error:
            errors.append(str(error))
            continue
        kinds.add(kind["name"])
        errors += [f"{label.get('record_id')}: {p}" for p in problems(kind["label_schema"], label)]
    if len(kinds) > 1:
        errors.append(f"Labels mix experiments {sorted(kinds)}")
    if errors:
        raise Refused("\n".join(errors))
    by_record = defaultdict(dict)
    for label in labels:
        by_record[label["record_id"]][label["labeller"]] = label["label"]
    labellers = sorted({who for votes in by_record.values() for who in votes})
    if len(labellers) != 2:
        raise Refused(f"Agreement needs exactly two labellers, found {labellers}")
    both = {r: v for r, v in sorted(by_record.items()) if len(v) == 2}
    a = [v[labellers[0]] for v in both.values()]
    b = [v[labellers[1]] for v in both.values()]
    disagreements = [
        {
            "record_id": r,
            labellers[0]: v[labellers[0]],
            labellers[1]: v[labellers[1]],
            "resolution": "",
            "resolved_by": "",
        }
        for r, v in both.items()
        if v[labellers[0]] != v[labellers[1]]
    ]
    kappa = cohen_kappa(a, b)
    summary = dict(
        labellers=labellers,
        records_labelled_by_both=len(both),
        records_missing_a_label=len(by_record) - len(both),
        raw_agreement=(len(both) - len(disagreements)) / len(both) if both else None,
        cohen_kappa=kappa,
    )
    if kappa is None and both:
        summary["cohen_kappa_note"] = (
            "Undefined: both labellers used one identical category, so chance agreement is 1"
        )
    return summary, disagreements


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    s = sub.add_parser("sheets")
    s.add_argument("records")
    s.add_argument("--selection", required=True)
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
    try:
        if args.command == "sheets":
            print(sheets(args.records, args.selection, args.labeller, args.out))
        elif args.command == "collect":
            labels, quarantined, errors = collect(args.sheets, args.labelled_at, args.guide_version)
            if errors:
                raise Refused("\n".join(errors))
            out = fresh(args.out)
            out.write_text(
                "".join(json.dumps(x, sort_keys=True) + "\n" for x in labels),
                encoding="utf-8",
                newline="\n",
            )
            if quarantined:
                fresh(f"{args.out}.quarantined.jsonl").write_text(
                    "".join(json.dumps(x, sort_keys=True) + "\n" for x in quarantined),
                    encoding="utf-8",
                    newline="\n",
                )
            print(
                f"{len(labels)} labels written to {out}; {len(quarantined)} quarantined (labeller saw tool output)"
            )
        else:
            summary, disagreements = agree(read_jsonl(args.labels))
            out = fresh(args.out)
            with out.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(
                    handle,
                    ["record_id", *summary["labellers"], "resolution", "resolved_by"],
                    lineterminator="\n",
                )
                writer.writeheader()
                writer.writerows(disagreements)
            print(json.dumps(summary, indent=2))
    except Refused as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
