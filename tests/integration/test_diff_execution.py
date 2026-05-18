from dataclasses import FrozenInstanceError
from pathlib import Path
from unittest.mock import patch

import pytest

from cryoopt.application.analyze_project import analyze_prepared_project
from cryoopt.application.compare_project import compare_project_execution_bytes
from cryoopt.application.diff_execution import DiffExecution
from cryoopt.contracts.diff import RunOutcomeReference
from cryoopt.contracts.validation import ValidationReport

PROJECT = Path(__file__).parents[2] / "examples/golden/gld_010/project.json"
PAIR = ("total-a-reference", "total-b-payload-plus")


def test_diff_retains_exact_runs_without_analyzing_twice() -> None:
    with patch(
        "cryoopt.application.compare_project.analyze_prepared_project",
        wraps=analyze_prepared_project,
    ) as analyze:
        outcome = compare_project_execution_bytes(
            PROJECT.read_bytes(),
            baseline_scenario_id=PAIR[0],
            scenario_ids=PAIR,
        )

    assert isinstance(outcome, DiffExecution)
    assert analyze.call_count == 2
    assert not outcome.validation_reports
    for reference, run in zip(
        outcome.diff.scenario_outcomes, outcome.runs, strict=True
    ):
        assert isinstance(reference, RunOutcomeReference)
        assert reference.checksum == run.checksum
        assert reference.input_fingerprint == run.input.input_fingerprint
        assert reference.result_fingerprint == run.result_fingerprint
    with pytest.raises(FrozenInstanceError):
        outcome.runs = ()  # type: ignore[misc]


def test_diff_execution_retains_root_validation_failure() -> None:
    outcome = compare_project_execution_bytes(b"{}", baseline_scenario_id="baseline")
    assert isinstance(outcome, ValidationReport)
