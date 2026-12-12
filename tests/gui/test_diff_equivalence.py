"""Check that the desktop, CLI and Python select the same scenarios."""

import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QPlainTextEdit
from pytestqt.qtbot import QtBot
from tests.gui._export_support import choose_bundle
from tests.gui.test_interface_equivalence import _assert_diagnostics
from tests.gui.test_main_window import window as window
from tests.gui.test_workflow_boundaries import wait_idle

from cryoopt.application.compare_project import compare_project_execution_bytes
from cryoopt.application.diff_execution import DiffExecution
from cryoopt.application.export_manifest import verify_export_bundle
from cryoopt.contracts.diff import (
    ReportOutcomeReference,
    RunOutcomeReference,
    ScenarioDiff,
)
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.contracts.status import FeasibilityStatus, ReserveStatus
from cryoopt.gui.analysis_actions import _DiffDialog
from cryoopt.gui.main_window import MainWindow
from cryoopt.gui.project_session import draft_bytes
from cryoopt.io.diff_integrity import diff_checksums_match
from cryoopt.io.diff_json import load_scenario_diff
from cryoopt.visualization.diff_views import diff_views
from cryoopt.visualization.view_cells import pointer_value, view_source

ROOT = Path(__file__).parents[2]
TOTAL = ("total-a-reference", "total-b-payload-plus")


def _fixture(case: str) -> tuple[bytes, str, tuple[str, ...]]:
    name = "gld_004" if case == "cables" else "gld_010"
    document = json.loads(
        (ROOT / "examples/golden" / name / "project.json").read_bytes()
    )
    if case == "cables":
        other = deepcopy(document["scenarios"][0])
        other["scenario_id"] = "cable-count-4"
        other["system"]["cable_assemblies"][0]["count"] = 4
        unselected = deepcopy(other)
        unselected["scenario_id"] = "not-selected"
        document["scenarios"].extend((other, unselected))
        return draft_bytes(document), "nominal", ("nominal", "cable-count-4")
    if case == "incompatible":
        return draft_bytes(document), TOTAL[0], (TOTAL[0], "incremental-a-reference")
    if case == "resource-error":
        # One scenario refers to a missing cooling curve.
        document["catalog_manifests"] = [
            {
                "catalog_id": "missing",
                "catalog_version": "1.0.0",
                "content_hash": "sha256:" + "a" * 64,
                "source_kind": "user_snapshot",
                "resource_path": "missing.json",
                "expected_evidence_status": "unreviewed",
                "expected_licensing_status": "user_supplied",
            }
        ]
        document["scenarios"][1]["system"]["nodes"][1]["capacity"]["record"] = {
            "source_kind": "catalog",
            "catalog_id": "missing",
            "record_id": "capacity",
            "record_version": "1.0.0",
        }
        return draft_bytes(document), TOTAL[0], TOTAL
    if case == "condition-warning":
        record = document["scenarios"][1]["system"]["nodes"][1]["capacity"]["record"]
        record["source_conditions"] = ["different documented source condition"]
        return draft_bytes(document), TOTAL[0], TOTAL
    return draft_bytes(document), TOTAL[1], tuple(reversed(TOTAL))


def _select_and_compare(
    window: MainWindow, qtbot: QtBot, baseline: str, selected: tuple[str, ...]
) -> DiffExecution:
    accepted: list[tuple[str, tuple[str, ...]]] = []

    def choose() -> None:
        dialog = QApplication.activeModalWidget()
        assert isinstance(dialog, _DiffDialog)
        for index in range(dialog.scenarios.count()):
            item = dialog.scenarios.item(index)
            assert item is not None
            item.setSelected(item.text() in selected)
        dialog.baseline.setCurrentText(baseline)
        accepted.append(
            (
                dialog.baseline.currentText(),
                tuple(item.text() for item in dialog.scenarios.selectedItems()),
            )
        )
        buttons = dialog.findChild(QDialogButtonBox)
        assert buttons is not None
        button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        assert button is not None
        button.click()

    QTimer.singleShot(0, choose)
    window.commands["compare"].trigger()
    assert len(accepted) == 1
    assert accepted[0][0] == baseline
    assert set(accepted[0][1]) == set(selected)
    qtbot.waitUntil(lambda: window.session.result_current, timeout=20000)
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0, timeout=20000)
    result = window.session.result
    assert isinstance(result, DiffExecution)
    return result


def _stable(diff: ScenarioDiff) -> dict[str, Any]:
    # Run IDs and timestamps vary, so the file checksums can differ too.
    payload = diff.model_dump(
        mode="json", exclude={"comparison_id", "created_at_utc", "artifact_hash"}
    )
    for outcome in payload["scenario_outcomes"]:
        outcome.pop("artifact_hash")
        outcome.pop(
            "run_id" if outcome["outcome_type"] == "analysis_run" else "report_id"
        )
    return payload


def _assert_exact_references(execution: DiffExecution) -> None:
    runs = {run.checksum: run for run in execution.runs}
    reports = {report.checksum: report for report in execution.validation_reports}
    references = execution.diff.scenario_outcomes
    assert {item.checksum for item in references} == runs.keys() | reports.keys()
    assert len(references) == len(runs) + len(reports)
    for item in references:
        if isinstance(item, RunOutcomeReference):
            run = runs[item.checksum]
            assert item.run_id == run.run_id
            assert item.scenario_id == run.input.scenario_id
            assert item.input_fingerprint == run.input.input_fingerprint
            assert item.result_fingerprint == run.result_fingerprint
            assert item.status == run.status
            assert item.stage_ids == tuple(
                sorted(stage.stage_id for stage in run.stage_balances)
            )
            assert tuple(
                (entry.cable_id, entry.calculation_status, entry.applicability_status)
                for entry in item.cable_statuses
            ) == tuple(
                (cable.cable_id, cable.calculation_status, cable.applicability_status)
                for cable in sorted(run.cable_results, key=lambda cable: cable.cable_id)
            )
        else:
            assert isinstance(item, ReportOutcomeReference)
            report = reports[item.checksum]
            assert item.report_id == report.report_id
            assert item.status == report.status


def test_built_in_wiring_example_compares_and_exports(
    window: MainWindow,
    qtbot: QtBot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window.commands["example"].trigger()
    wait_idle(window, qtbot)
    assert window.session.draft["project_id"] == "first-slice"

    window.commands["wiring_example"].trigger()
    wait_idle(window, qtbot)
    assert window.session.draft["project_id"] == "synthetic-wiring-comparison"
    assert window.session.source_path is None
    window.scenario.setCurrentText("alternate-wiring")
    window.commands["analyze"].trigger()
    wait_idle(window, qtbot)
    run = window.session.result
    assert isinstance(run, AnalysisRunV2)
    assert run.status.feasibility_status is FeasibilityStatus.FEASIBLE
    chamber = next(stage for stage in run.stage_balances if stage.stage_id == "mxc")
    assert chamber.cooling_required_w == pytest.approx(3.22e-6)
    assert chamber.reserve_fraction == pytest.approx(0.08)
    assert chamber.reserve_status is ReserveStatus.BELOW_RESERVE
    window.results.reserve_button.click()
    warning = window.findChild(QDialog, "cooling-reserve-details")
    assert warning is not None and warning.isVisible()
    details = warning.findChild(QPlainTextEdit, "cooling-reserve-breakdown")
    assert details is not None
    assert "mxc — Required reserve target missed" in details.toPlainText()
    assert "Actual reserve 8%, target 25%" in details.toPlainText()
    warning.close()

    execution = _select_and_compare(
        window, qtbot, "baseline", ("baseline", "alternate-wiring")
    )
    assert execution.diff.status.value == "complete"
    baseline = next(
        run for run in execution.runs if run.input.scenario_id == "baseline"
    )
    baseline_chamber = next(
        stage for stage in baseline.stage_balances if stage.stage_id == "mxc"
    )
    assert baseline_chamber.reserve_fraction == pytest.approx(0.48)
    assert baseline_chamber.reserve_status is ReserveStatus.MEETS_RESERVE

    output = tmp_path / "wiring-results"
    output.mkdir()
    choose_bundle(monkeypatch, output)
    window.commands["bundle"].trigger()
    wait_idle(window, qtbot)
    manifest = verify_export_bundle(output)
    assert manifest.checksum == execution.diff.checksum
    assert (output / "comparison_metrics.csv").is_file()


@pytest.mark.parametrize(
    "case",
    ("cables", "same-basis", "incompatible", "resource-error", "condition-warning"),
)
def test_gui_dialog_api_and_cli_diffs_match(
    window: MainWindow, qtbot: QtBot, tmp_path: Path, case: str
) -> None:
    data, baseline, selected = _fixture(case)
    source = tmp_path / "project.json"
    source.write_bytes(data)
    window.project_actions.open_path(str(source))
    qtbot.waitUntil(lambda: window.session.source_path == str(source), timeout=10000)
    assert window.session.data == data
    gui = _select_and_compare(window, qtbot, baseline, selected)
    api = compare_project_execution_bytes(
        data, source_path=source, baseline_scenario_id=baseline, scenario_ids=selected
    )
    assert isinstance(api, DiffExecution)
    command = subprocess.run(
        [
            sys.executable,
            "-m",
            "cryoopt",
            "compare",
            str(source),
            "--baseline",
            baseline,
            "--compact",
            *(
                argument
                for scenario in selected
                for argument in ("--scenario", scenario)
            ),
        ],
        cwd=tmp_path,
        capture_output=True,
        timeout=60,
        check=False,
    )
    expected_status = {
        "cables": "incomplete",
        "same-basis": "complete",
        "incompatible": "failed",
        "resource-error": "incomplete",
        "condition-warning": "complete",
    }[case]
    assert command.returncode == (0 if expected_status == "complete" else 6), (
        command.stderr
    )
    cli = load_scenario_diff(command.stdout)
    for diff in (gui.diff, api.diff, cli):
        assert diff_checksums_match(diff)
        assert diff.status.value == expected_status
        assert diff.baseline_scenario_id == baseline
        assert tuple(item.scenario_id for item in diff.scenario_outcomes) == tuple(
            sorted(selected)
        )
        assert _stable(diff) == _stable(api.diff)
    for execution in (gui, api):
        _assert_exact_references(execution)
    for actual, expected in zip(gui.runs, api.runs, strict=True):
        assert actual.model_dump(
            exclude={"run_id", "created_at_utc", "artifact_hash"}
        ) == expected.model_dump(exclude={"run_id", "created_at_utc", "artifact_hash"})
    for actual_report, expected_report in zip(
        gui.validation_reports, api.validation_reports, strict=True
    ):
        assert actual_report.model_dump(
            exclude={"report_id", "created_at_utc", "artifact_hash"}
        ) == expected_report.model_dump(
            exclude={"report_id", "created_at_utc", "artifact_hash"}
        )
    diagnostics = (
        *gui.diff.diagnostics,
        *(item for run in gui.runs for item in run.diagnostics),
        *(item for report in gui.validation_reports for item in report.diagnostics),
    )
    _assert_diagnostics(window, diagnostics)
    assert window.results.views == diff_views(gui.diff)
    payload = view_source(gui.diff).payload
    for view in window.results.views:
        for row in view.rows:
            for cell in row.cells:
                assert pointer_value(payload, cell.source.path) == cell.raw_value
    assert window.results.table.source_model.view is window.results.selected_view
    assert expected_status in window.results.status.text()
    assert source.read_bytes() == data
    if case == "cables":
        assert any(row.scope.value == "cable" for row in cli.metrics)
        assert all(
            run.status.calculation_status.value == "complete" for run in gui.runs
        )
        assert any(
            cell.absolute_delta not in (None, 0.0)
            for row in cli.metrics
            for cell in row.cells
        )
        assert any(
            cell.source_status.value == "metric_unavailable"
            and cell.source_value is None
            for row in cli.metrics
            if row.scope.value == "cable"
            for cell in row.cells
        )
    elif case == "incompatible":
        assert not cli.metrics
        assert {item.code for item in cli.diagnostics} == {
            "COMPARISON_INCOMPATIBLE_RUN"
        }
    elif case == "resource-error":
        assert len(gui.validation_reports) == 1
        assert gui.validation_reports[0].status.value == "resource_error"
        for metric in cli.metrics:
            unavailable = next(
                cell for cell in metric.cells if cell.scenario_id == TOTAL[1]
            )
            assert unavailable.source_value is None
            assert (
                unavailable.absolute_delta is None
                and unavailable.relative_delta is None
            )
    elif case == "condition-warning":
        assert any(
            item.code == "COMPARISON_CAPACITY_CONDITIONS_DIFFER"
            for item in cli.diagnostics
        )
        capacity_index = next(
            index
            for index, view in enumerate(window.results.views)
            if view.view_id.endswith(":capacity")
        )
        window.results.selector.setCurrentIndex(capacity_index)
        assert "source conditions are not normalized" in window.results.notices.text()
