import json
import shutil
from pathlib import Path
from typing import Any, cast

import pytest
from tests.matrix_evidence_support import run_tool, write_cell

from cryoopt.io.reproducibility_json import load_reproducibility_report


def test_default_matrix_covers_supported_platforms(tmp_path: Path) -> None:
    expected = (
        "ubuntu-24.04-arm64-py3.12",
        "ubuntu-24.04-arm64-py3.13",
        "macos-15-py3.12",
        "macos-15-py3.13",
    )
    evidence = tmp_path / "evidence"
    for cell_id in expected:
        runner, _, python_version = cell_id.rpartition("-py")
        linux = runner.startswith("ubuntu-")
        write_cell(
            evidence,
            cell_id,
            python_version=f"{python_version}.9",
            platform_name="Linux-test" if linux else "macOS-15.0-arm64",
            machine="aarch64" if linux else "arm64",
            os_release={
                "id": "ubuntu" if linux else "macos",
                "version_id": "24.04" if linux else "15.0",
            },
        )
    output = tmp_path / "summary.json"
    result = run_tool(evidence, output, tmp_path / "reports", None)
    summary = json.loads(output.read_text(encoding="utf-8"))
    assert result.returncode == 0, result.stderr
    assert summary["status"] == "passed"
    assert summary["expected_cells"] == list(expected)


def test_matrix_evidence_reconciles_runs_and_blocks_server_substitution(
    tmp_path: Path,
) -> None:
    evidence = tmp_path / "evidence"
    cells = ("ubuntu-24.04-py3.12", "windows-2025-py3.12")
    write_cell(
        evidence,
        cells[0],
        python_version="3.12.9",
        platform_name="Linux-test-x86_64",
        machine="x86_64",
        os_release={"id": "ubuntu", "version_id": "24.04"},
    )
    write_cell(
        evidence,
        cells[1],
        python_version="3.12.9",
        platform_name="Windows-Server-2025-AMD64",
        machine="AMD64",
        os_release={
            "edition": "ServerStandard",
            "id": "windows",
            "release": "Server 2025",
        },
    )
    output = tmp_path / "summary.json"
    reports = tmp_path / "reports"

    result = run_tool(evidence, output, reports, cells)
    summary = cast(dict[str, Any], json.loads(output.read_text(encoding="utf-8")))

    assert result.returncode == 0
    assert summary["status"] == "passed_with_policy_limitation"
    assert summary["release_status"] == "blocked"
    assert summary["platform_matrix_qualifies"] is False
    assert summary["source_revision"] == "a" * 40
    assert summary["cells"][0]["distribution"]["sha256"].startswith("sha256:")
    assert summary["platform_policy_limitations"]
    assert summary["cells"][1]["platform_policy_status"] == "non_qualifying"
    diffs = summary["reproducibility"]
    assert len(diffs) == 1
    report = load_reproducibility_report((reports / diffs[0]["report"]).read_bytes())
    assert report.status.value == "exact"
    benchmark_diffs = summary["benchmark_reproducibility"]
    assert len(benchmark_diffs) == 1
    benchmark_report = load_reproducibility_report(
        (reports / benchmark_diffs[0]["report"]).read_bytes()
    )
    assert benchmark_report.status.value == "exact"
    assert benchmark_diffs[0]["report"] != diffs[0]["report"]


def test_complete_windows_11_matrix_is_platform_qualifying(tmp_path: Path) -> None:
    evidence = tmp_path / "evidence"
    cells = tuple(
        f"{runner}-py{python_version}"
        for runner in ("ubuntu-24.04", "macos-15", "windows-11")
        for python_version in ("3.12", "3.13")
    )
    platforms = {
        "ubuntu-24.04": (
            "Linux-test-x86_64",
            "x86_64",
            {"id": "ubuntu", "version_id": "24.04"},
        ),
        "macos-15": (
            "macOS-15.0-arm64-arm-64bit",
            "arm64",
            {"id": "macos", "version_id": "15.0"},
        ),
        "windows-11": (
            "Windows-11-AMD64",
            "AMD64",
            {"edition": "Professional", "id": "windows", "release": "11"},
        ),
    }
    for cell_id in cells:
        runner, _, python_version = cell_id.rpartition("-py")
        platform_name, machine, os_release = platforms[runner]
        write_cell(
            evidence,
            cell_id,
            python_version=f"{python_version}.9",
            platform_name=platform_name,
            machine=machine,
            os_release=os_release,
        )
    output = tmp_path / "summary.json"

    result = run_tool(evidence, output, tmp_path / "reports", cells)
    summary = cast(dict[str, Any], json.loads(output.read_text(encoding="utf-8")))

    assert result.returncode == 0
    assert summary["status"] == "passed"
    assert summary["release_status"] == "not_determined"
    assert summary["platform_matrix_qualifies"] is True
    assert summary["platform_policy_limitations"] == []
    assert len(summary["reproducibility"]) == 15


@pytest.mark.parametrize("ubuntu", ("ubuntu-24.04", "ubuntu-24.04-arm64"))
def test_macos_linux_matrix_qualifies_without_windows(
    tmp_path: Path,
    ubuntu: str,
) -> None:
    evidence = tmp_path / "evidence"
    cells = tuple(
        f"{runner}-py{python}"
        for runner in (ubuntu, "macos-26")
        for python in ("3.12", "3.13")
    )
    for cell in cells:
        runner, _, python = cell.rpartition("-py")
        is_linux = runner.startswith("ubuntu-")
        machine = "aarch64" if ubuntu.endswith("arm64") else "x86_64"
        write_cell(
            evidence,
            cell,
            python_version=f"{python}.9",
            platform_name="Linux-test" if is_linux else "macOS-26.0-arm64",
            machine=machine if is_linux else "arm64",
            os_release={
                "id": "ubuntu" if is_linux else "macos",
                "version_id": "24.04" if is_linux else "26.0",
            },
        )
    output = tmp_path / "summary.json"
    result = run_tool(evidence, output, tmp_path / "reports", cells)
    summary = json.loads(output.read_text(encoding="utf-8"))

    assert result.returncode == 0, result.stderr
    assert summary["status"] == "passed"
    assert summary["platform_policy"] == "ubuntu24-macos-arm64-v1"
    assert summary["platform_matrix_qualifies"] is True
    assert summary["deferred_platforms"] == ["Windows 11 x86_64"]
    assert len(summary["reproducibility"]) == 6


def test_matrix_evidence_rejects_a_missing_expected_cell(tmp_path: Path) -> None:
    evidence = tmp_path / "evidence"
    present = "ubuntu-24.04-py3.12"
    write_cell(
        evidence,
        present,
        python_version="3.12.9",
        platform_name="Linux-test-x86_64",
        machine="x86_64",
        os_release={"id": "ubuntu", "version_id": "24.04"},
    )
    output = tmp_path / "failed-summary.json"

    result = run_tool(
        evidence,
        output,
        tmp_path / "reports",
        (present, "macos-15-py3.12"),
    )
    summary = cast(dict[str, Any], json.loads(output.read_text(encoding="utf-8")))

    assert result.returncode == 1
    assert summary["status"] == "failed"
    assert summary["error"] == "MatrixEvidenceError"
    assert "missing=['macos-15-py3.12']" in summary["message"]


def test_matrix_evidence_rejects_tampered_cell_evidence(tmp_path: Path) -> None:
    pristine = tmp_path / "pristine"
    cells = ("ubuntu-24.04-py3.12", "ubuntu-24.04-py3.13")
    for cell_id in cells:
        _, _, python_version = cell_id.rpartition("-py")
        write_cell(
            pristine,
            cell_id,
            python_version=f"{python_version}.9",
            platform_name="Linux-test-x86_64",
            machine="x86_64",
            os_release={"id": "ubuntu", "version_id": "24.04"},
        )

    for case in ("wheel", "median", "fingerprints", "os", "revision"):
        evidence = tmp_path / case
        shutil.copytree(pristine, evidence)
        cell = evidence / cells[0]
        smoke_path = cell / "smoke.json"
        benchmark_path = cell / "benchmark.json"
        if case == "wheel":
            wheel = next((cell / "distribution").iterdir())
            wheel.write_bytes(wheel.read_bytes() + b"tampered")
        elif case in {"median", "fingerprints"}:
            benchmark = json.loads(benchmark_path.read_text(encoding="utf-8"))
            if case == "median":
                benchmark["median_s"] = 0.2
            else:
                benchmark["result_fingerprints"][0] = "sha256:" + "f" * 64
            benchmark_path.write_text(json.dumps(benchmark), encoding="utf-8")
        else:
            smoke = json.loads(smoke_path.read_text(encoding="utf-8"))
            if case == "os":
                smoke["environment"]["os_release"]["version_id"] = "22.04"
            else:
                smoke["candidate"]["source_revision"] = "f" * 40
            smoke_path.write_text(json.dumps(smoke), encoding="utf-8")

        output = tmp_path / f"{case}-summary.json"
        result = run_tool(
            evidence,
            output,
            tmp_path / f"{case}-reports",
            cells,
        )
        summary = json.loads(output.read_text(encoding="utf-8"))

        assert result.returncode == 1, case
        assert summary["status"] == "failed", case
