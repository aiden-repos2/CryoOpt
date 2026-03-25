import json
import subprocess
import sys
from argparse import Namespace
from copy import deepcopy
from pathlib import Path
from typing import Any, cast

import pytest

from cryoopt.cli import analyze, app
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.run import RunStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    FeasibilityStatus,
)


def _run(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "cryoopt", *arguments],
        check=False,
        capture_output=True,
        text=True,
    )


def _status(
    *,
    calculation: CalculationStatus = CalculationStatus.COMPLETE,
    applicability: ApplicabilityStatus = ApplicabilityStatus.APPLICABLE,
    feasibility: FeasibilityStatus = FeasibilityStatus.FEASIBLE,
) -> RunStatus:
    return RunStatus(
        calculation_status=calculation,
        applicability_status=applicability,
        evidence_status=EvidenceStatus.NOT_ASSESSED,
        feasibility_status=feasibility,
    )


def _multi_scenario(reference_bytes: bytes) -> bytes:
    document = cast(dict[str, Any], json.loads(reference_bytes))
    scenarios = cast(list[dict[str, Any]], document["scenarios"])
    alternate = deepcopy(scenarios[0])
    alternate["scenario_id"] = "alternate"
    alternate["name"] = "Alternate"
    scenarios.append(alternate)
    return json.dumps(document).encode()


def test_analyze_command_emits_one_compact_run(
    tmp_path: Path, reference_bytes: bytes
) -> None:
    project = tmp_path / "project.json"
    project.write_bytes(reference_bytes)

    result = _run("analyze", str(project), "--compact")
    payload = json.loads(result.stdout)

    assert result.returncode == 0
    assert result.stderr == ""
    assert "\n" not in result.stdout.rstrip("\n")
    assert ": " not in result.stdout
    assert payload["run_schema_version"] == 1
    assert payload["input"]["scenario_id"] == "baseline"


def test_analyze_writes_the_same_typed_run(
    tmp_path: Path,
    reference_bytes: bytes,
    capsys: pytest.CaptureFixture[str],
) -> None:
    project = tmp_path / "project.json"
    output = tmp_path / "run.json"
    project.write_bytes(reference_bytes)

    exit_code = app.main(
        ["analyze", str(project), "--output", str(output), "--compact"]
    )

    assert exit_code == 0
    assert json.loads(capsys.readouterr().out) == json.loads(
        output.read_text(encoding="utf-8")
    )


def test_invalid_and_missing_projects_return_typed_reports(tmp_path: Path) -> None:
    invalid = tmp_path / "invalid.json"
    invalid.write_text('{"schema_version": 999}', encoding="utf-8")

    invalid_result = _run("analyze", str(invalid), "--compact")
    missing_result = _run("analyze", str(tmp_path / "missing.json"), "--compact")

    assert invalid_result.returncode == 3
    assert json.loads(invalid_result.stdout)["status"] == "invalid"
    assert missing_result.returncode == 4
    assert json.loads(missing_result.stdout)["status"] == "resource_error"


def test_scenario_selection_error_has_a_stable_request_envelope(
    tmp_path: Path, reference_bytes: bytes
) -> None:
    project = tmp_path / "project.json"
    project.write_bytes(_multi_scenario(reference_bytes))

    result = _run("analyze", str(project), "--compact")
    envelope = json.loads(result.stdout)

    assert result.returncode == 3
    assert envelope == {
        "diagnostics": [
            {
                "code": "ANALYSIS_SCENARIO_SELECTION_INVALID",
                "message": (
                    "scenario_id is required for a project with multiple scenarios"
                ),
                "severity": "error",
            }
        ],
        "error_schema_version": 1,
        "exit_code": 3,
        "status": "request_error",
    }
    selected = _run("analyze", str(project), "--scenario", "alternate", "--compact")
    assert selected.returncode == 0
    assert json.loads(selected.stdout)["input"]["scenario_id"] == "alternate"


def test_analysis_statuses_have_stable_exit_codes() -> None:
    success = (_status(), _status(feasibility=FeasibilityStatus.INFEASIBLE))
    degraded = (
        _status(
            calculation=CalculationStatus.INCOMPLETE,
            feasibility=FeasibilityStatus.UNAVAILABLE,
        ),
        _status(
            applicability=ApplicabilityStatus.SCREENING_ONLY,
            feasibility=FeasibilityStatus.UNAVAILABLE,
        ),
        _status(
            applicability=ApplicabilityStatus.OUT_OF_DOMAIN,
            feasibility=FeasibilityStatus.UNAVAILABLE,
        ),
        _status(feasibility=FeasibilityStatus.HEATING_REQUIRED),
        _status(feasibility=FeasibilityStatus.INDETERMINATE_ZERO_CAPACITY),
    )

    assert all(analyze._analysis_exit_code(status) == 0 for status in success)
    assert all(analyze._analysis_exit_code(status) == 5 for status in degraded)


def test_output_cannot_overwrite_source_project(
    tmp_path: Path,
    reference_bytes: bytes,
    capsys: pytest.CaptureFixture[str],
) -> None:
    project = tmp_path / "project.json"
    project.write_bytes(reference_bytes)

    exit_code = app.main(
        ["analyze", str(project), "--output", str(project), "--compact"]
    )

    assert exit_code == 7
    assert json.loads(capsys.readouterr().out)["status"] == "output_error"
    assert project.read_bytes() == reference_bytes

    output_directory = tmp_path / "existing-directory"
    output_directory.mkdir()
    exit_code = app.main(
        ["analyze", str(project), "--output", str(output_directory), "--compact"]
    )
    assert exit_code == 7
    assert json.loads(capsys.readouterr().out)["status"] == "output_error"


def test_syntax_and_unexpected_failures_keep_reserved_codes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    syntax = _run("analyze")
    assert syntax.returncode == 2
    assert syntax.stdout == ""

    def fail(_arguments: Namespace) -> int:
        raise RuntimeError("synthetic defect")

    monkeypatch.setattr(app, "run_analyze", fail)
    exit_code = app.main(["analyze", str(tmp_path / "unused.json")])
    assert exit_code == 10
    assert json.loads(capsys.readouterr().out)["status"] == "internal_error"
