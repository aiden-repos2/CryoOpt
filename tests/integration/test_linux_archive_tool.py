import os
import subprocess
from pathlib import Path

import pytest
from tools.linux.run_archive import unpack_source

ROOT = Path(__file__).parents[2]
MATCHED_RUNTIME_TESTS = (
    "test_frozen_runtime_aliases.py",
    "test_frozen_runtime_audit.py",
    "test_frozen_runtime_inventory.py",
    "test_frozen_runtime_manifest.py",
)


def test_linux_archive_checks_embedded_revision_before_extraction(
    tmp_path: Path,
) -> None:
    source = tmp_path / "repository"
    source.mkdir()

    def git(*args: str) -> str:
        return subprocess.check_output(
            ["git", "-C", str(source), *args], text=True
        ).strip()

    git("init", "--initial-branch=main")
    git("config", "user.name", "Archive Test")
    git("config", "user.email", "archive@example.test")
    git("config", "commit.gpgsign", "false")
    (source / "input.txt").write_text("frozen source", encoding="utf-8")
    git("add", "input.txt")
    git("commit", "-m", "Add source")
    revision = git("rev-parse", "HEAD")
    archive = tmp_path / "source.tar"
    git("archive", "--output", str(archive), revision)
    destination = tmp_path / "extracted"

    with pytest.raises(ValueError, match="differs"):
        unpack_source(archive, destination, "a" * 40)
    assert not destination.exists()
    unpack_source(archive, destination, revision)
    assert (destination / "input.txt").read_text() == "frozen source"


@pytest.mark.parametrize("prefix", ("", "sdist-"))
@pytest.mark.skipif(os.name == "nt", reason="Shell stubs require POSIX executables")
def test_linux_check_preserves_existing_evidence_before_any_checks(
    tmp_path: Path,
    prefix: str,
) -> None:
    binaries = tmp_path / "bin"
    binaries.mkdir()
    uname = binaries / "uname"
    uname.write_text("#!/bin/sh\nprintf aarch64\n", encoding="utf-8")
    uname.chmod(0o755)
    evidence = tmp_path / f"{prefix}ubuntu-24.04-arm64-py3.12"
    evidence.mkdir()
    log = evidence / "check.log"
    log.write_text("original log", encoding="utf-8")
    result = subprocess.run(
        ["bash", str(ROOT / "tools/linux/check.sh"), "3.12", "a" * 40],
        env={
            **os.environ,
            "PATH": f"{binaries}{os.pathsep}{os.environ['PATH']}",
            "CRYOOPT_EVIDENCE_ROOT": str(tmp_path),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "must not exist" in result.stderr
    assert list(evidence.iterdir()) == [log]
    assert log.read_text() == "original log"


def test_linux_check_leaves_native_runtime_audits_to_macos() -> None:
    script = (ROOT / "tools/linux/check.sh").read_text(encoding="utf-8")

    for test_name in MATCHED_RUNTIME_TESTS:
        assert f"--ignore=tests/unit/{test_name}" in script


def test_linux_check_measures_only_the_qt_free_source_scope() -> None:
    script = (ROOT / "tools/linux/check.sh").read_text(encoding="utf-8")

    assert script.count("--omit='src/cryoopt/gui/*'") == 2
