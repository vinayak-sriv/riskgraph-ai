"""Select pilot records from the pinned clones, before any RiskGraph scan.

Writes a record manifest and a selection manifest bound to it by SHA-256 for
both experiments. Selection is deterministic from the recorded seed; nothing
here reads tool output.

  sample.py CLONES_DIR --eligibility ELIGIBILITY.json --seed N --out-pilot DIR --out-sensitivity DIR
"""

import argparse
import hashlib
import json
import random
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from eligibility_facts import HISTORY_RULE, MAIN_JAVA, git  # noqa: E402

PROTOCOL = "pr-pilot-selection-v1"
WINDOW = {"from": "2015-01-01"}  # "to" is each repository's pinned commit date
# Security-stratum and other-stratum quotas per repository: 24 + 16 = 40 changes.
QUOTAS = {
    "murraco_spring-boot-jwt": (3, 2),
    "abhi9720_BankingPortal-API": (3, 2),
    "sqshq_piggymetrics": (4, 2),
    "hb0730_boot-admin": (3, 2),
    "spring-petclinic_spring-petclinic-rest": (4, 3),
    "jhipster_jhipster-sample-app": (4, 3),
    "elunez_eladmin": (3, 2),
}
ENTITY_GREP = r"@(Entity|Document|TableName)"
ENTITY = re.compile(r"^\s*@(Entity|Document|TableName)\b", re.M)
CLASS = re.compile(r"\b(?:class|record)\s+(\w+)")
PACKAGE = re.compile(r"^\s*package\s+([\w.]+)\s*;", re.M)
FIELD = re.compile(
    r"^\s*(?:@\w+(?:\([^)]*\))?\s*)*(?:(?:private|protected|public|final|transient)\s+)+"
    r"([\w<>\[\],.? ]+?)\s+(\w+)\s*(?:=[^;]*)?;\s*$"
)


def short_id(prefix, *parts):
    return prefix + hashlib.sha256(":".join(parts).encode()).hexdigest()[:16]


def assign_splits(groups, seed):
    """Seed-only assignment by family group, recorded before sampling."""
    order = sorted(set(groups))
    random.Random(seed).shuffle(order)  # noqa: S311 - reproducible selection, not security
    development = (len(order) + 1) // 2
    return {g: ("development" if i < development else "final") for i, g in enumerate(order)}


def mined_changes(repo, sha, until, quota, seed, base):
    log = [
        "log",
        "--no-merges",
        "--format=%H",
        f"--since={WINDOW['from']}",
        f"--until={until}T23:59:59",
        sha,
    ]
    candidates = git(repo, *log, "--", *MAIN_JAVA).split()
    security = set(git(repo, *log, "-G", HISTORY_RULE, "--", *MAIN_JAVA).split())
    pools = {
        "security": sorted(c for c in candidates if c in security),
        "other": sorted(c for c in candidates if c not in security),
    }
    roots = set(git(repo, "rev-list", "--max-parents=0", sha).split())
    records, strata = [], []
    for name, count in zip(("security", "other"), quota, strict=True):
        pool = [c for c in pools[name] if c not in roots]  # a root commit has no base
        picked = random.Random(f"{seed}:{repo.name}:{name}").sample(pool, min(count, len(pool)))  # noqa: S311
        strata.append(
            dict(
                name=f"{repo.name}:{name}",
                rule=HISTORY_RULE if name == "security" else "not security",
                population=len(pool),
                sampled=len(picked),
            )
        )
        for head in sorted(picked):
            records.append(
                dict(
                    base,
                    id=short_id("pp-", base["repository"], head),
                    kind="MINED_COMMIT",
                    base_commit=git(repo, "rev-parse", f"{head}^1").strip(),
                    head_commit=head,
                    changed_files=git(
                        repo, "diff-tree", "--no-commit-id", "-r", "--name-only", f"{head}^1", head
                    ).split(),
                )
            )
    return records, strata


def entities(repo, sha, base):
    out, seen = [], set()
    blobs = {}
    for entry in git(repo, "ls-tree", "-r", "-z", sha).split("\0"):
        if entry:
            meta, path = entry.split("\t", 1)
            blobs[path] = meta.split()[2]
    # One grep narrows the files; each match is then read by blob id (long-path safe).
    found = git(repo, "grep", "-l", "-z", "-E", ENTITY_GREP, sha, "--", *MAIN_JAVA)
    for path in sorted({hit.split(":", 1)[1] for hit in found.split("\0") if hit}):
        text = git(repo, "cat-file", "blob", blobs[path])
        marker = ENTITY.search(text)
        if not marker:
            continue
        name = CLASS.search(text, marker.end())
        if not name or (path, name.group(1)) in seen:
            continue
        seen.add((path, name.group(1)))
        body = text[name.end() :]
        fields = [
            {"name": m.group(2), "type": m.group(1).strip()}
            for line in body.splitlines()
            if (m := FIELD.match(line)) and " static " not in f" {line} " and "(" not in m.group(1)
        ]
        package = PACKAGE.search(text)
        out.append(
            dict(
                base,
                id=short_id("sr-", base["repository"], path, name.group(1)),
                commit=sha,
                source_path=path,
                class_name=name.group(1),
                package=package.group(1) if package else "",
                annotations=[f"@{marker.group(1)}"],
                fields=fields,
            )
        )
    return out


def write(directory, experiment, records, selection):
    directory.mkdir(parents=True, exist_ok=True)
    records_path, selection_path = directory / "records.jsonl", directory / "selection.json"
    for path in (records_path, selection_path):
        if path.exists():
            sys.exit(f"Refusing to overwrite {path}")
    records_path.write_text(
        "".join(json.dumps(r, sort_keys=True) + "\n" for r in records),
        encoding="utf-8",
        newline="\n",
    )
    selection["records_sha256"] = hashlib.sha256(records_path.read_bytes()).hexdigest()
    selection_path.write_text(
        json.dumps(selection, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"{experiment}: {len(records)} records -> {records_path}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("clones", type=Path)
    parser.add_argument("--eligibility", type=Path, required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--out-pilot", type=Path, required=True)
    parser.add_argument("--out-sensitivity", type=Path, required=True)
    args = parser.parse_args()
    eligibility = json.loads(args.eligibility.read_text(encoding="utf-8"))
    repos = {r["clone"]: r for r in eligibility["repositories"]}
    splits = assign_splits([r["family"] for r in repos.values()], args.seed)
    today = date.today().isoformat()
    pilot, sensitivity, strata = [], [], []
    for clone, info in sorted(repos.items()):
        repo = args.clones / clone
        if git(repo, "rev-parse", "HEAD").strip() != info["commit"]:
            sys.exit(f"{clone}: clone HEAD is not the pinned commit")
        common = dict(
            repository=info["repository"],
            repository_group=info["family"],
            split=splits[info["family"]],
        )
        records, repo_strata = mined_changes(
            repo,
            info["commit"],
            info["commit_date"],
            QUOTAS[clone],
            args.seed,
            dict(
                common,
                license_spdx=info["licence"]["spdx"],
                selected_by=PROTOCOL,
                selected_at=today,
            ),
        )
        pilot += records
        strata += repo_strata
        sensitivity += entities(repo, info["commit"], dict(common))
    base = dict(
        schema_version="1.0.0",
        protocol_version=PROTOCOL,
        created_at=today,
        seed=args.seed,
        repository_groups=splits,
    )
    write(
        args.out_pilot,
        "pr-pilot",
        pilot,
        dict(
            base,
            experiment="pr-pilot",
            parameters=dict(
                date_window=dict(WINDOW, to=max(r["commit_date"] for r in repos.values())),
                strata=strata,
            ),
        ),
    )
    write(
        args.out_sensitivity,
        "sensitivity",
        sensitivity,
        dict(base, experiment="sensitivity", parameters={}),
    )


if __name__ == "__main__":
    main()
