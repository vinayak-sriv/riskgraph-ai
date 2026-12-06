"""Record the exact local inputs without reading credentials or environment files."""

import hashlib
import platform
import subprocess
from importlib.metadata import version
from pathlib import Path


def evaluation_provenance(root: Path, *, source_mode: bool) -> dict:
    paths = [
        root / "datasets/risk-corpus/tools/corpus.py",
        root / "datasets/risk-corpus/manifest.json",
        root / "tools/evaluation/decision_metrics.py",
        root / "tools/evaluation/source_corpus.py",
        root / "tools/evaluation/provenance.py",
        *sorted((root / "services/graph-risk-service/app").glob("*.py")),
        root / "services/graph-risk-service/app/policy-v1.yml",
    ]
    if source_mode:
        paths.extend(sorted((root / "services/java-analyzer/src/main").rglob("*.java")))
        paths.extend(
            [
                root / "services/java-analyzer/src/main/resources/sensitivity-policy.yml",
                root
                / "services/platform-api/src/main/java/ai/riskgraph/platform/service/CanonicalGraphInputBuilder.java",
                root
                / "services/platform-api/src/main/java/ai/riskgraph/platform/service/SourceScanService.java",
                root
                / "services/platform-api/src/main/java/ai/riskgraph/platform/service/ScanIdentityFactory.java",
            ]
        )
        for service in ("java-analyzer", "platform-api"):
            jar = root / f"services/{service}/target/{service}-0.1.0-SNAPSHOT.jar"
            if jar.is_file():
                paths.append(jar)
    files = {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in paths
    }
    try:
        head = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, timeout=10, text=True
        ).strip()
        dirty = bool(
            subprocess.check_output(
                ["git", "-c", "core.safecrlf=false", "status", "--porcelain"],
                cwd=root,
                timeout=10,
                text=True,
            ).strip()
        )
    except (OSError, subprocess.SubprocessError):
        head, dirty = None, None
    return {
        "project_head": head,
        "working_tree_dirty": dirty,
        "identity_note": "A dirty tree requires these file hashes; HEAD alone does not identify evaluated code",
        "python_version": platform.python_version(),
        "dependencies": {name: version(name) for name in ("pydantic", "networkx", "jsonschema")},
        "files_sha256": files,
    }
