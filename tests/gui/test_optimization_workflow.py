"""Desktop optimization uses the same pinned study as the CLI and Python API."""

import csv
import json
from pathlib import Path
from threading import Event

import pytest
from PySide6.QtWidgets import QDialog, QFileDialog, QInputDialog, QMessageBox
from pytestqt.qtbot import QtBot
from tests.conftest import ROOT
from tests.gui.test_main_window import window as window
from tests.integration._optimization_support import (
    authored_document,
    authored_problem,
    cable_document,
    project,
    ref,
)

import cryoopt.application.optimization_evaluation as optimization_evaluation
from cryoopt.application.optimization_bundle import save_optimization_study
from cryoopt.application.optimization_workflow import (
    OptimizationStudy,
    run_optimization,
)
from cryoopt.gui.main_window import MainWindow
from cryoopt.gui.optimization_dialog import OptimizationDialog
from cryoopt.gui.project_session import ProjectSession
from cryoopt.gui.project_storage import content_hash
from cryoopt.io.catalog_json import catalog_content_hash
from cryoopt.io.project_json import canonical_project_json, load_project_json


def _open_source(window: MainWindow, path: Path) -> None:
    data = canonical_project_json(project(cable_document()))
    path.write_bytes(data)
    session = ProjectSession(load_project_json(data))
    session.mark_saved(data, str(path), content_hash(data))
    window.bind_session(session)


def test_dialog_creates_finite_pinned_cable_choices(qtbot: QtBot) -> None:
    source = project(cable_document())
    dialog = OptimizationDialog(source, ref(source))
    qtbot.addWidget(dialog)
    dialog.counts.setText("2, 3")
    problem = dialog.problem()
    assert problem.mode == "generated_cable"
    assert problem.source_project == ref(source)
    assert problem.generated_cable is not None
    assert tuple(item.count for item in problem.generated_cable.count_options) == (2, 3)
    assert problem.objectives[0].metric.target_id == "stage-50k"
    assert problem.combination_count == 2
    dialog.counts.setText("2, -1")
    with pytest.raises(ValueError, match="positive whole-number"):
        dialog.problem()


@pytest.mark.parametrize(
    ("count_text", "evaluated_count", "has_solution"),
    (("2, 3", 2, True), ("1", 1, False)),
    ids=("feasible", "no-feasible"),
)
def test_desktop_runs_saves_and_reopens_current_study(
    window: MainWindow,
    qtbot: QtBot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    count_text: str,
    evaluated_count: int,
    has_solution: bool,
) -> None:
    source = tmp_path / "project.json"
    bundle = tmp_path / "study"
    _open_source(window, source)

    def accept(dialog: OptimizationDialog) -> int:
        dialog.counts.setText(count_text)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(OptimizationDialog, "exec", accept)
    window.optimization.optimize()
    qtbot.waitUntil(lambda: window.session.result_current, timeout=30000)
    qtbot.waitUntil(lambda: window.jobs.settled, timeout=30000)
    study = window.session.result
    assert isinstance(study, OptimizationStudy)
    assert study.result.completion_status == "complete"
    assert study.result.evaluated_count == evaluated_count
    assert (study.result.selected_candidate_id is not None) is has_solution
    assert window.results.views
    solution_view = next(
        item for item in window.results.views if item.view_id == "optimization-selected"
    )
    assert bool(solution_view.rows) is has_solution
    assert window.commands["save_study"].isEnabled()

    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda *args, **kwargs: (str(bundle), ""),
    )
    window.optimization.save_study()
    qtbot.waitUntil(lambda: window.jobs.settled, timeout=30000)
    assert (bundle / "result.json").is_file()

    _open_source(window, source)
    monkeypatch.setattr(
        QFileDialog,
        "getExistingDirectory",
        lambda *args, **kwargs: str(bundle),
    )
    window.optimization.open_study()
    qtbot.waitUntil(lambda: window.session.result_current, timeout=30000)
    reopened = window.session.result
    assert isinstance(reopened, OptimizationStudy)
    assert reopened.result.checksum == study.result.checksum
    assert (reopened.result.selected_candidate_id is not None) is has_solution
    assert window.commands["report"].isEnabled()

    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args, **kwargs: QMessageBox.StandardButton.No,
    )
    window.result_actions.compose_report()
    qtbot.waitUntil(lambda: window.report.document is not None, timeout=30000)
    assert window.report.document is not None
    assert window.report_generation == window.session.generation
    assert bool(window.report.document.sections[2].tables[0].rows) is has_solution

    exported = tmp_path / "study-export"
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda *args, **kwargs: (str(exported), ""),
    )
    monkeypatch.setattr(
        QInputDialog,
        "getItem",
        lambda *args, **kwargs: ("Tables and report", True),
    )
    window.exports.optimization_bundle()
    qtbot.waitUntil(lambda: window.jobs.settled, timeout=30000)
    assert (exported / "manifest.json").is_file()
    if not has_solution:
        with (exported / "optimization_candidates.csv").open(newline="") as handle:
            rows = tuple(csv.DictReader(handle))
        assert rows
        assert all(row["is_solution"] == "false" for row in rows)


def test_changed_project_during_choice_dialog_discards_work(
    window: MainWindow,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _open_source(window, tmp_path / "project.json")

    def accept(_dialog: OptimizationDialog) -> int:
        draft = window.session.draft
        draft["extensions"] = {"note": "changed while choosing"}
        window._edited(draft)
        window.recovery.timer.stop()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(OptimizationDialog, "exec", accept)
    window.optimization.optimize()
    assert window.session.active_request is None
    assert window.jobs.settled
    assert window.session.result is None


def test_desktop_saves_and_reopens_unverified_study(
    window: MainWindow,
    qtbot: QtBot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "project.json"
    bundle = tmp_path / "unverified-study"
    _open_source(window, source)

    def fail_analysis(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("forward run unavailable")

    monkeypatch.setattr(optimization_evaluation, "analyze_project_bytes", fail_analysis)
    monkeypatch.setattr(
        OptimizationDialog,
        "exec",
        lambda _dialog: QDialog.DialogCode.Accepted,
    )
    window.optimization.optimize()
    qtbot.waitUntil(lambda: window.session.result_current, timeout=30000)
    qtbot.waitUntil(lambda: window.jobs.settled, timeout=30000)
    study = window.session.result
    assert isinstance(study, OptimizationStudy)
    assert study.result.completion_status == "complete_unverified"
    assert study.result.selected_candidate_id is None
    assert "Selection withheld" in window.results.status.text()
    assert window.commands["save_study"].isEnabled()
    assert "Selection withheld" in " ".join(window.results.views[1].notices)

    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda *args, **kwargs: (str(bundle), ""),
    )
    window.optimization.save_study()
    qtbot.waitUntil(lambda: window.jobs.settled, timeout=30000)
    assert (bundle / "result.json").is_file()

    _open_source(window, source)
    monkeypatch.setattr(
        QFileDialog,
        "getExistingDirectory",
        lambda *args, **kwargs: str(bundle),
    )
    window.optimization.open_study()
    qtbot.waitUntil(lambda: window.session.result_current, timeout=30000)
    reopened = window.session.result
    assert isinstance(reopened, OptimizationStudy)
    assert reopened.result.checksum == study.result.checksum
    assert "Selection withheld" in window.results.status.text()


def test_authored_study_opens_without_using_bundle_input_as_project_path(
    window: MainWindow,
    qtbot: QtBot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = project(authored_document())
    problem = authored_problem((source,))
    reference = problem.authored_designs[0].project
    study = run_optimization(problem, {reference.project_fingerprint: source})
    bundle = tmp_path / "authored-study"
    save_optimization_study(bundle, study)
    monkeypatch.setattr(
        QFileDialog,
        "getExistingDirectory",
        lambda *args, **kwargs: str(bundle),
    )
    window.optimization.open_study()
    qtbot.waitUntil(lambda: window.session.result_current, timeout=30000)
    assert isinstance(window.session.result, OptimizationStudy)
    assert window.session.result.result.checksum == study.result.checksum
    assert window.session.source_path is None
    assert window.session.dirty
    assert window.commands["report"].isEnabled()


def test_discard_pending_study_reaches_worker_and_publishes_nothing(
    window: MainWindow,
    qtbot: QtBot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _open_source(window, tmp_path / "project.json")
    monkeypatch.setattr(
        OptimizationDialog,
        "exec",
        lambda _dialog: QDialog.DialogCode.Accepted,
    )
    started = Event()
    release = Event()
    observed: list[bool] = []

    def pause(*args: object, **kwargs: object) -> None:
        started.set()
        assert release.wait(10)
        cancelled = kwargs["cancelled"]
        assert callable(cancelled)
        observed.append(cancelled())
        raise RuntimeError("deliberately stopped after cancellation")

    monkeypatch.setattr("cryoopt.gui.optimization_actions.run_optimization", pause)
    window.optimization.optimize()
    qtbot.waitUntil(started.is_set, timeout=10000)
    window.jobs.cancel()
    release.set()
    qtbot.waitUntil(lambda: window.jobs.settled, timeout=10000)
    assert observed == [True]
    assert window.session.result is None


def test_desktop_requests_exact_bundled_catalog_before_search(
    window: MainWindow,
    qtbot: QtBot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    document = json.loads((ROOT / "examples/golden/gld_009/project.json").read_text())
    document["schema_version"] = 2
    document["scenarios"] = document["scenarios"][:1]
    cable_source = cable_document()
    cable = cable_source["scenarios"][0]["system"]["cable_assemblies"][0]
    cable["anchors"] = [
        cable["anchors"][0],
        {
            "node_id": "stage-4k",
            "path_position": {"value": 1.0, "unit": "m"},
        },
    ]
    document["scenarios"][0]["system"]["cable_assemblies"] = [cable]
    document["model_policy"]["model_versions"].update(
        cable_source["model_policy"]["model_versions"]
    )
    document["scenarios"][0]["operating_case"] = {
        "case_id": "nominal",
        "workload_id": "fixed-payload",
        "kind": "nominal",
        "required_for_design": True,
        "required_channels": [
            {
                "channel_kind": "readout",
                "count": 2,
                "cable_assembly_ids": [cable["cable_id"]],
            }
        ],
        "required_stage_ids": ["stage-4k"],
    }
    catalog = json.loads((ROOT / "examples/golden/gld_009/catalog.json").read_text())
    manifest = catalog["manifest"]
    manifest["source_kind"] = "bundled"
    manifest.pop("resource_path")
    manifest["content_hash"] = catalog_content_hash(catalog)
    document["catalog_manifests"] = [manifest]
    source = project(document)
    project_data = canonical_project_json(source)
    project_path = tmp_path / "project.json"
    catalog_path = tmp_path / "catalog.json"
    project_path.write_bytes(project_data)
    catalog_path.write_text(json.dumps(catalog), encoding="utf-8")
    session = ProjectSession(load_project_json(project_data))
    session.mark_saved(project_data, str(project_path), content_hash(project_data))
    window.bind_session(session)
    monkeypatch.setattr(
        OptimizationDialog,
        "exec",
        lambda _dialog: QDialog.DialogCode.Accepted,
    )
    choices: list[str] = []

    def choose(*args: object, **kwargs: object) -> tuple[str, str]:
        choices.append(str(args[1]))
        return str(catalog_path), ""

    monkeypatch.setattr(QFileDialog, "getOpenFileName", choose)
    window.optimization.optimize()
    qtbot.waitUntil(lambda: window.session.result_current, timeout=30000)
    assert len(choices) == 1
    assert manifest["catalog_id"] in choices[0]
    assert isinstance(window.session.result, OptimizationStudy)
    assert window.session.result.result.completion_status == "complete"
    assert window.session.result.bundled_catalog_paths == {
        (manifest["catalog_id"], manifest["catalog_version"]): catalog_path
    }
