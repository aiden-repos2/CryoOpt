import json
import subprocess
import sys
from argparse import Namespace
from copy import deepcopy
from pathlib import Path
from typing import Any, cast

import pytest

from cryoopt.cli import app, compare
from cryoopt.contracts.diff import DiffStatus


def _run(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "cryoopt", *arguments],
        check=False,
        capture_output=True,
        text=True,
    )


def _diff_project(reference_bytes: bytes) -> bytes:
    document = cast(dict[str, Any], json.loads(reference_bytes))
    scenarios = cast(list[dict[str, Any]], document["scenarios"])
    for scenario_id in ("alternate", "excluded"):
        scenario = deepcopy(scenarios[0])
        scenario["scenario_id"] = scenario_id
        scenario["name"] = scenario_id.title()
        scenarios.append(scenario)
    return json.dumps(document).encode()


def test_compare_defaults_to_all_scenarios(
    tmp_path: Path, reference_bytes: bytes
) -> None:
    project = tmp_path / "project.json"
    project.write_bytes(_diff_project(reference_bytes))

    result = _run("compare", str(project), "--baseline", "baseline", "--compact")
    payload = json.loads(result.stdout)

    assert result.returncode == 0
    assert result.stderr == ""
    assert "\n" not in result.stdout.rstrip("\n")
    assert ": " not in result.stdout
    assert payload["comparison_schema_version"] == 1
    assert payload["baseline_scenario_id"] == "baseline"
    assert len(payload["scenario_outcomes"]) == 3


def test_repeated_scenarios_select_a_subset_and_write_the_document(
    tmp_path: Path,
    reference_bytes: bytes,
    capsys: pytest.CaptureFixture[str],
) -> None:
    project = tmp_path / "project.json"
    output = tmp_path / "diff.json"
    project.write_bytes(_diff_project(reference_bytes))

    exit_code = app.main(
        [
            "compare",
            str(project),
            "--baseline",
            "baseline",
            "--scenario",
            "baseline",
            "--scenario",
            "alternate",
            "--output",
            str(output),
            "--compact",
        ]
    )
    stdout = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert json.loads(output.read_text(encoding="utf-8")) == stdout
    assert {item["scenario_id"] for item in stdout["scenario_outcomes"]} == {
        "alternate",
        "baseline",
    }


def test_invalid_and_missing_projects_return_typed_reports(tmp_path: Path) -> None:
    invalid = tmp_path / "invalid.json"
    invalid.write_text('{"schema_version": 999}', encoding="utf-8")

    invalid_result = _run(
        "compare", str(invalid), "--baseline", "baseline", "--compact"
    )
    missing_result = _run(
        "compare",
        str(tmp_path / "missing.json"),
        "--baseline",
        "baseline",
        "--compact",
    )

    assert invalid_result.returncode == 3
    assert json.loads(invalid_result.stdout)["status"] == "invalid"
    assert missing_result.returncode == 4
    assert json.loads(missing_result.stdout)["status"] == "resource_error"


def test_selection_errors_are_stable_request_outcomes(
    tmp_path: Path, reference_bytes: bytes
) -> None:
    project = tmp_path / "project.json"
    project.write_bytes(_diff_project(reference_bytes))

    result = _run("compare", str(project), "--baseline", "unknown", "--compact")
    envelope = json.loads(result.stdout)

    assert result.returncode == 3
    assert envelope["error_schema_version"] == 1
    assert envelope["status"] == "request_error"
    assert envelope["exit_code"] == 3
    assert envelope["diagnostics"][0]["code"] == "COMPARISON_BASELINE_MISSING"
    assert envelope["diagnostics"][0]["severity"] == "error"
    assert envelope["diagnostics"][0]["message"]


def test_diff_statuses_have_stable_exit_codes() -> None:
    assert compare._diff_exit_code(DiffStatus.COMPLETE) == 0
    assert compare._diff_exit_code(DiffStatus.INCOMPLETE) == 6
    assert compare._diff_exit_code(DiffStatus.FAILED) == 6


def test_output_failures_do_not_overwrite_or_mix_stdout(
    tmp_path: Path,
    reference_bytes: bytes,
    capsys: pytest.CaptureFixture[str],
) -> None:
    project = tmp_path / "project.json"
    source = _diff_project(reference_bytes)
    project.write_bytes(source)

    overwrite_code = app.main(
        ["compare", str(project), "--baseline", "baseline", "--output", str(project)]
    )
    assert overwrite_code == 7
    assert json.loads(capsys.readouterr().out)["status"] == "output_error"
    assert project.read_bytes() == source

    output_directory = tmp_path / "existing-directory"
    output_directory.mkdir()
    write_code = app.main(
        [
            "compare",
            str(project),
            "--baseline",
            "baseline",
            "--output",
            str(output_directory),
            "--compact",
        ]
    )
    assert write_code == 7
    assert json.loads(capsys.readouterr().out)["status"] == "output_error"


def test_syntax_and_unexpected_failures_keep_reserved_codes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    syntax = _run("compare", str(tmp_path / "project.json"))
    assert syntax.returncode == 2
    assert syntax.stdout == ""

    def fail(_arguments: Namespace) -> int:
        raise RuntimeError("synthetic defect")

    monkeypatch.setattr(app, "run_compare", fail)
    exit_code = app.main(
        ["compare", str(tmp_path / "unused.json"), "--baseline", "baseline"]
    )
    assert exit_code == 10
    assert json.loads(capsys.readouterr().out)["status"] == "internal_error"
