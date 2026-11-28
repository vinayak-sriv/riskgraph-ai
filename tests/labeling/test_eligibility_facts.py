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


def _repo(tmp_path, files):
    import subprocess

    def run(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)

    run("init", "-q")
    run("config", "user.name", "t")
    run("config", "user.email", "t@example.com")
    for i, (path, data) in enumerate(files):
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        run("add", ".")
        run("commit", "-q", "-m", f"c{i}")
    run("remote", "add", "origin", "https://github.com/example/app.git")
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
