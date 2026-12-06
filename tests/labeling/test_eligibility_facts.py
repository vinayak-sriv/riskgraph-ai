import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools/labeling"))
from eligibility_facts import form  # noqa: E402


def test_annotation_forms_match_the_analyzer_boundary():
    assert form("\"hasAuthority('bas:org:query')\"") == "literal single role/authority"
    assert form("\"hasRole('ROLE_ADMIN')\"") == "literal single role/authority"
    assert form("\"hasAnyAuthority('a', 'b')\"") == "literal any-of roles/authorities"
    assert form('"hasRole(@roles.OWNER_ADMIN)"') == "bean reference (@bean...)"
    assert form('"@el.check()"') == "bean reference (@bean...)"
    assert form("\"#oauth2.hasScope('server')\"").startswith("SpEL")
    assert (
        form('"hasAuthority(\\"" + AuthoritiesConstants.ADMIN + "\\")"')
        == "constant or concatenation"
    )
    assert form("\"hasRole('A') or hasRole('B')\"") == "combined expression"


def _repo(tmp_path, files, long_paths=False):
    import subprocess

    def run(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)

    run("init", "-q")
    if long_paths:
        # Windows Git needs this only to create the fixture; it is removed
        # again below so the generator itself is tested without it.
        run("config", "core.longpaths", "true")
    run("config", "user.name", "t")
    run("config", "user.email", "t@example.com")
    for i, (path, data) in enumerate(files):
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        run("add", ".")
        run("commit", "-q", "-m", f"c{i}")
    run("remote", "add", "origin", "https://github.com/example/app.git")
    if long_paths:
        run("config", "--unset", "core.longpaths")
    return tmp_path


def test_non_ascii_and_invalid_utf8_sources_do_not_fail(tmp_path):
    from eligibility_facts import facts

    java = "src/main/java/a/UserController.java"
    source = "// 用户管理 – café\n@RestController\nclass UserController {\n  @PreAuthorize(\"hasRole('ADMIN')\")\n  void x() {}\n}\n"
    repo = _repo(
        tmp_path,
        [
            ("LICENSE", b"MIT License\n"),
            (java, source.encode()),
            ("src/main/java/a/Bad.java", b"class Bad { /* \xff\xfe */ }\n"),
        ],
    )
    result = facts(repo)
    assert result["annotation_forms"] == {"@PreAuthorize literal single role/authority": 1}
    assert any("Bad.java" in s for s in result["undecodable_sources"])
    assert not any("UserController" in s for s in result["undecodable_sources"])


def test_security_stratum_counts_controller_mapping_changes(tmp_path):
    from eligibility_facts import facts

    path = "src/main/java/a/PetController.java"
    repo = _repo(
        tmp_path,
        [
            ("LICENSE", b"MIT License\n"),
            (path, b"class PetController {}\n"),
            (
                path,
                b'@RestController\nclass PetController {\n  @GetMapping("/pets") void list() {}\n}\n',
            ),
            (
                path,
                b'@RestController\nclass PetController {\n  @GetMapping("/pets") void list() {}\n  int unrelated = 1;\n}\n',
            ),
        ],
    )
    history = facts(repo)["history"]
    assert history["candidate_commits_touching_main_java"] == 3
    assert history["candidate_commits_in_security_stratum"] == 1


def test_security_stratum_only_counts_matches_in_production_java(tmp_path):
    from eligibility_facts import facts

    main = "src/main/java/a/PetService.java"
    test = "src/test/java/a/PetControllerTest.java"
    repo = _repo(
        tmp_path,
        [
            ("LICENSE", b"MIT License\n"),
            (main, b"class PetService {}\n"),
            # Test-only change mentioning a mapping annotation: not a candidate at all.
            (test, b'@RestController class PetControllerTest { @GetMapping("/x") void t() {} }\n'),
            # Production change without a match, plus a matching test line in the same commit.
            (main, b"class PetService { int a; }\n"),
        ],
    )
    # The last commit also touches the test file so both files change together.
    import subprocess

    (tmp_path / main).write_bytes(b"class PetService { int b; }\n")
    (tmp_path / test).write_bytes(
        b'@RestController class PetControllerTest { @PostMapping("/y") void t() {} }\n'
    )
    subprocess.run(
        ["git", "-C", str(tmp_path), "commit", "-qam", "both"], check=True, capture_output=True
    )
    history = facts(repo)["history"]
    assert history["candidate_commits_touching_main_java"] == 3
    assert history["candidate_commits_in_security_stratum"] == 0


def test_long_source_paths_are_read_by_blob_id(tmp_path):
    from eligibility_facts import facts

    deep = (
        "src/main/java/"
        + "/".join(["very_long_package_segment_name"] * 9)
        + "/AdminController.java"
    )
    assert len(deep) > 260
    repo = _repo(
        tmp_path,
        [
            ("LICENSE", b"MIT License\n"),
            (deep, b"class A {\n  @PreAuthorize(\"hasRole('ADMIN')\")\n  void a() {}\n}\n"),
        ],
        long_paths=True,
    )
    import subprocess

    unset = subprocess.run(
        ["git", "-C", str(repo), "config", "--local", "--get", "core.longpaths"],
        capture_output=True,
    )
    assert unset.returncode != 0, "fixture must not leave core.longpaths set for the generator"
    assert facts(repo)["annotation_forms"] == {"@PreAuthorize literal single role/authority": 1}
