import ast
import re
import subprocess
import sys
import tarfile
import tomllib
from pathlib import Path

from cryoopt.application.runtime_environment import ANALYSIS_DEPENDENCIES

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "src/cryoopt"


def test_distribution_metadata_names_runtime_and_typing_contracts() -> None:
    configuration = tomllib.loads((ROOT / "pyproject.toml").read_text())
    project = configuration["project"]
    package_data = configuration["tool"]["setuptools"]["package-data"]["cryoopt"]

    assert project["readme"] == "README.md"
    assert project["license"] == "BSD-3-Clause"
    assert project["scripts"] == {
        "cryoopt": "cryoopt.cli.app:main",
        "cryoopt-desktop": "cryoopt.gui.app:main",
    }
    assert "Typing :: Typed" in project["classifiers"]
    assert package_data == [
        "py.typed",
        "resources/*.json",
        "resources/*.md",
        "resources/*.csv",
        "resources/cryoopt.png",
    ]
    assert (SOURCE / "py.typed").is_file()


def test_declared_dependencies_match_production_imports_and_runtime_capture() -> None:
    configuration = tomllib.loads((ROOT / "pyproject.toml").read_text())
    declared = {
        _requirement_name(requirement)
        for requirement in configuration["project"]["dependencies"]
    }
    imported = {
        name
        for path in SOURCE.rglob("*.py")
        for name in _import_roots(path)
        if name != "cryoopt" and name not in sys.stdlib_module_names
    }

    optional = {
        "PySide6": "pyside6",
        "shiboken6": "shiboken6",
        "plotly": "plotly",
        "reportlab": "reportlab",
    }
    assert declared == (imported - optional.keys()) | set(ANALYSIS_DEPENDENCIES)
    extras = configuration["project"]["optional-dependencies"]
    desktop = {_requirement_name(item) for item in extras["desktop"]}
    assert desktop == set(optional.values())
    assert not desktop & declared


def test_source_distribution_manifest_carries_developer_and_test_inputs() -> None:
    entries = {
        line.strip()
        for line in (ROOT / "MANIFEST.in").read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }

    metadata_entry = (
        "include CONTRIBUTING.md LICENSE README.md SECURITY.md pyproject.toml"
    )
    assert metadata_entry in entries
    assert "recursive-include docs *.json *.md" in entries
    assert "recursive-include examples *.json *.md *.py" in entries
    assert "recursive-include model_cards *.md" in entries
    assert "recursive-include schemas *.json" in entries
    assert "recursive-include src/cryoopt/resources *.md" in entries
    assert "recursive-include tests *.py" in entries
    assert "recursive-include tools *.py" in entries
    assert "recursive-include tools/desktop *.spec" in entries
    assert "recursive-include tools/desktop Dockerfile *.md" in entries
    assert "recursive-include tools/desktop/notices *.json *.txt *.md *.h" in entries
    assert (
        "recursive-include tools/desktop/qt_patches "
        "CMakeLists.txt *.md *.mm *.cpp *.h *.patch"
    ) in entries


def test_built_source_distribution_contains_rebuild_inputs(tmp_path: Path) -> None:
    build = subprocess.run(
        [
            sys.executable,
            "-m",
            "build",
            "--sdist",
            "--outdir",
            str(tmp_path),
        ],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert build.returncode == 0, build.stderr

    with tarfile.open(next(tmp_path.glob("cryoopt-*.tar.gz")), "r:gz") as source:
        files = {
            Path(*Path(member.name).parts[1:]).as_posix()
            for member in source
            if member.isfile()
        }

    assert {
        "tools/desktop/Dockerfile",
        "tools/desktop/README.md",
        "tools/desktop/cryoopt.svg",
        "src/cryoopt/resources/cryoopt.png",
    } <= files
    assert not {".gitattributes", ".gitignore", ".github/workflows/ci.yml"} & files


def test_core_import_does_not_require_optional_reportlab() -> None:
    check = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; sys.modules['reportlab'] = None; "
            "from cryoopt import export_optimization_study",
        ],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert check.returncode == 0, check.stderr


def _requirement_name(requirement: str) -> str:
    match = re.match(r"[A-Za-z0-9_.-]+", requirement)
    assert match is not None
    return match.group().lower()


def _import_roots(path: Path) -> set[str]:
    roots: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            roots.update(alias.name.partition(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.partition(".")[0])
    return roots
