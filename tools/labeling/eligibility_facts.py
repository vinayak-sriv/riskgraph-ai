"""Read eligibility facts from pinned clones without checking out or running anything.

Every fact comes from `git show <sha>:<path>` or `git log` on the pinned commit
and carries a path:line reference, so a reviewer can check it by hand.

  eligibility_facts.py CLONES_DIR REPO_DIR_NAME [...] --out FACTS.json
"""

import argparse
import hashlib
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

ANNOTATION = re.compile(r"@(PreAuthorize|PostAuthorize|Secured|RolesAllowed)\s*\((.*)\)")
METHOD_SECURITY = re.compile(r"@Enable(Global)?MethodSecurity\b(\([^)]*\))?")
REQUEST_RULES = re.compile(
    r"(permitAll\(\)|anyRequest\(\)\.\w+\(\)|authorizeHttpRequests|authorizeRequests|"
    r"authorizeExchange|\.authenticated\(\)|denyAll\(\)|\.anonymous\(\)|web\.ignoring\(\))"
)
SECURITY_PROPERTY = re.compile(r"^\s*([\w.-]*security[\w.-]*)\s*[:=]\s*(.+)$", re.IGNORECASE)
ENTITY = re.compile(r"@(Entity|Document|TableName)\b")
BOOT = re.compile(
    r"spring-boot[\w-]*(?:</artifactId>\s*<version>|:|['\"]\s*version\s*['\"])\s*([0-9][\w.-]*)"
)
MAIN_JAVA = ("*/src/main/java/*.java", "src/main/java/*.java")
HISTORY_RULE = (
    r"@PreAuthorize|@PostAuthorize|@Secured|@RolesAllowed|"
    r"permitAll|authorizeHttpRequests|authorizeRequests|SecurityFilterChain|HttpSecurity|"
    r"@(Request|Get|Post|Put|Delete|Patch)Mapping|@(Rest)?Controller"
)


def git(repo, *args, undecodable=None):
    """Run git and decode its output as UTF-8 regardless of the platform locale.

    Bytes that are not valid UTF-8 are replaced, and the call is recorded in
    `undecodable` so a reviewer can see which sources were read lossily.
    """
    raw = subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, timeout=120
    ).stdout
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        if undecodable is not None:
            undecodable.append(" ".join(args))
        return raw.decode("utf-8", errors="replace")


def form(expression):
    """Classify an annotation argument without claiming RiskGraph supports it."""
    e = expression.strip()
    if re.fullmatch(r"\"(hasRole|hasAuthority)\('[^']+'\)\"", e):
        return "literal single role/authority"
    if re.fullmatch(r"\"(hasAnyRole|hasAnyAuthority)\(('[^']+'\s*,?\s*)+\)\"", e):
        return "literal any-of roles/authorities"
    if "@" in e.strip('"').split("(")[0] or re.search(r"\(@\w", e):
        return "bean reference (@bean...)"
    if "+" in e or re.match(r"[A-Z_.a-z]+\s*[,)]?$", e):
        return "constant or concatenation"
    if "#" in e:
        return "SpEL with method arguments or oauth2 (#...)"
    if re.search(r"\b(and|or|&&|\|\|)\b", e):
        return "combined expression"
    if e in ('"isAuthenticated()"', '"permitAll()"', '"isAnonymous()"'):
        return f"built-in {e.strip(chr(34))}"
    return "other"


def facts(repo):
    undecodable = []
    sha = git(repo, "rev-parse", "HEAD").strip()
    origin = git(repo, "config", "--get", "remote.origin.url").strip()
    # Blob ids from one tree listing; files are then read by id, never by
    # "<sha>:<path>", which fails for long paths on Windows ("Filename too long").
    blobs = {}
    for entry in git(repo, "ls-tree", "-r", "-z", sha).split("\0"):
        if entry:
            meta, path = entry.split("\t", 1)
            if meta.split()[1] == "blob":
                blobs[path] = meta.split()[2]
    paths = sorted(blobs)

    def read(path, lossy=None):
        seen = []
        text = git(repo, "cat-file", "blob", blobs[path], undecodable=seen)
        if seen and lossy is not None:
            lossy.append(path)
        return text

    out = dict(
        repository=origin,
        commit=sha,
        commit_date=git(repo, "show", "-s", "--format=%cs", sha).strip(),
    )
    licences = [
        p
        for p in paths
        if re.fullmatch(r"(?i)(licen[cs]e|copying)(\.\w+)?", Path(p).name) and p.count("/") == 0
    ]
    out["licence_files"] = [
        dict(
            path=p,
            sha256=hashlib.sha256(read(p).encode()).hexdigest(),
            first_line=read(p).strip().splitlines()[0][:80],
        )
        for p in licences
    ]
    java = [p for p in paths if p.endswith(".java") and "/src/main/java/" in f"/{p}"]
    builds = [p for p in paths if Path(p).name in ("pom.xml", "build.gradle", "build.gradle.kts")]
    config = [
        p
        for p in paths
        if re.search(r"/src/main/resources/application[\w-]*\.(properties|ya?ml)$", f"/{p}")
    ]
    out["counts"] = dict(main_java_files=len(java), build_files=len(builds))
    boot = set()
    for p in builds:
        text = read(p)
        boot.update(BOOT.findall(text))
        boot.update(re.findall(r"<spring-boot\.version>([^<]+)<", text))
    out["spring_boot_versions_declared"] = sorted(boot)
    forms, examples, method_sec, request, props, entities = Counter(), {}, [], [], [], []
    for p in java:
        text = read(p, undecodable)
        for n, line in enumerate(text.splitlines(), start=1):
            ref = f"{p}:{n}"
            if m := ANNOTATION.search(line):
                f = f"@{m.group(1)} {form(m.group(2))}"
                forms[f] += 1
                examples.setdefault(f, dict(ref=ref, text=line.strip()[:160]))
            if m := METHOD_SECURITY.search(line):
                method_sec.append(dict(ref=ref, text=line.strip()[:160]))
            if REQUEST_RULES.search(line):
                request.append(dict(ref=ref, text=line.strip()[:160]))
            if ENTITY.search(line) and not line.strip().startswith(("import", "//", "*")):
                entities.append(ref)
    for p in config:
        for n, line in enumerate(read(p, undecodable).splitlines(), start=1):
            if m := SECURITY_PROPERTY.match(line):
                props.append(dict(ref=f"{p}:{n}", text=line.strip()[:160]))
    out["annotation_forms"] = dict(forms.most_common())
    out["annotation_form_examples"] = examples
    out["method_security_enablement"] = method_sec
    out["request_level_rules"] = request[:40]
    out["request_level_rules_total"] = len(request)
    out["security_properties"] = props
    out["entity_declarations"] = len(entities)
    out["entity_refs"] = entities
    log = ["log", "--no-merges", "--format=%H", sha]
    out["history"] = dict(
        note="Candidate commits before any date window; human review decides which are benign.",
        non_merge_commits=len(git(repo, *log).split()),
        candidate_commits_touching_main_java=len(git(repo, *log, "--", *MAIN_JAVA).split()),
        # The rule must match a changed line in production Java itself, so the
        # stratum is a subset of the candidates; test-only matches never count.
        candidate_commits_in_security_stratum=len(
            git(repo, *log, "-G", HISTORY_RULE, "--", *MAIN_JAVA).split()
        ),
        security_stratum_rule=HISTORY_RULE,
    )
    out["undecodable_sources"] = undecodable
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("clones")
    parser.add_argument("repos", nargs="+")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    result = {name: facts(Path(args.clones) / name) for name in args.repos}
    Path(args.out).write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main()
