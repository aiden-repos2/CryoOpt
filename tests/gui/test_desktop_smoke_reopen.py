import json
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot
from tests.integration.test_nested_catalog_loading import _reference, _write_catalog
from tests.unit._typed_fixture import variant_document
from tools.desktop import smoke_outputs
from tools.desktop.smoke_workflow import SmokeWorkflow

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.contracts.run import AnalysisRun
from cryoopt.gui.project_storage import content_hash
from cryoopt.io.project_json import load_system_project


@pytest.fixture
def workflow_factory(
    qapp: QApplication,
    qtbot: QtBot,
    tmp_path: Path,
) -> Iterator[Callable[[Path | None], SmokeWorkflow]]:
    workflows: list[SmokeWorkflow] = []

    def create(project: Path | None) -> SmokeWorkflow:
        output = tmp_path / f"smoke-{len(workflows)}"
        output.mkdir()
        workflow = SmokeWorkflow(qapp, output, project)
        workflow.timer.stop()
        workflow.window.recovery.timer.stop()
        workflows.append(workflow)
        with qtbot.waitExposed(workflow.window, timeout=10000):
            workflow.window.show()
        return workflow

    yield create
    for workflow in workflows:
        _close_workflow(workflow, qtbot)


def _close_workflow(workflow: SmokeWorkflow, qtbot: QtBot) -> None:
    window = workflow.window
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0, timeout=20000)
    window.close()
    qtbot.waitUntil(lambda: not window.isVisible(), timeout=10000)
    window.result_actions.documents.close()
    window.deleteLater()


def test_smoke_reopens_exact_existing_project_through_real_desktop(
    workflow_factory: Callable[[Path | None], SmokeWorkflow],
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
) -> None:
    project = tmp_path / "old saved project.json"
    document = variant_document(reference_bytes, variants=False)
    document["project_id"] = "previous-bundle-project"
    data = json.dumps(document, indent=4).encode()
    project.write_bytes(data)
    workflow = workflow_factory(project)
    qtbot.waitUntil(
        lambda: workflow.window.session.source_path == str(project), timeout=10000
    )
    workflow.advance()
    qtbot.waitUntil(lambda: workflow.window.session.validation_current, timeout=10000)
    workflow.advance()
    qtbot.waitUntil(lambda: workflow.window.session.result_current, timeout=20000)
    qtbot.waitUntil(
        lambda: workflow.window.jobs.runner.pending_count == 0, timeout=20000
    )
    actual = workflow.window.session.result
    expected = analyze_project_bytes(data, source_path=project)
    assert isinstance(actual, AnalysisRun) and isinstance(expected, AnalysisRun)
    assert actual.input.source_project_snapshot == load_system_project(data)
    assert actual.result_fingerprint == expected.result_fingerprint
    assert workflow.report["input_project_path"] == str(project)
    assert workflow.report["opened_project_path"] == str(project)
    assert workflow.report["input_project_hash"] == content_hash(data)
    assert workflow.report["opened_project_hash"] == content_hash(data)
    assert workflow.report["third_party_notice_visible"] is True
    assert workflow.report["existing_project_supplied"] is True
    assert not (workflow.output / "project.json").exists()
    assert project.read_bytes() == data
    assert not workflow.window.errors


def test_smoke_detects_source_change_even_when_close_was_requested_as_passed(
    workflow_factory: Callable[[Path | None], SmokeWorkflow],
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
) -> None:
    project = tmp_path / "old.json"
    project.write_bytes(reference_bytes)
    workflow = workflow_factory(project)
    qtbot.waitUntil(
        lambda: workflow.window.jobs.runner.pending_count == 0, timeout=10000
    )
    changed = reference_bytes + b" "
    project.write_bytes(changed)
    workflow._close(True)
    assert workflow.report["status"] == "failed"
    assert workflow.report["source_project_unchanged"] is False
    assert "Source project changed" in workflow.window.errors[-1]
    assert project.read_bytes() == changed


def test_malformed_existing_project_is_preserved_and_not_replaced_with_reference(
    workflow_factory: Callable[[Path | None], SmokeWorkflow],
    qtbot: QtBot,
    tmp_path: Path,
) -> None:
    project = tmp_path / "malformed.json"
    project.write_bytes(b"{broken")
    workflow = workflow_factory(project)
    qtbot.waitUntil(lambda: bool(workflow.window.errors), timeout=10000)
    qtbot.waitUntil(
        lambda: workflow.window.jobs.runner.pending_count == 0, timeout=10000
    )
    workflow.advance()
    assert workflow.report["status"] == "failed"
    assert "opened_project_path" not in workflow.report
    assert project.read_bytes() == b"{broken"
    assert not (workflow.output / "project.json").exists()


def test_missing_existing_project_fails_before_creating_a_window(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    with pytest.raises(FileNotFoundError):
        SmokeWorkflow(qapp, tmp_path, tmp_path / "missing.json")


def test_smoke_without_project_keeps_packaged_reference_behavior(
    workflow_factory: Callable[[Path | None], SmokeWorkflow],
    qtbot: QtBot,
) -> None:
    workflow = workflow_factory(None)
    qtbot.waitUntil(
        lambda: workflow.window.session.source_path == str(workflow.project),
        timeout=10000,
    )
    assert workflow.project == workflow.output / "project.json"
    assert workflow.project.read_bytes() == workflow.data
    assert workflow.report["existing_project_supplied"] is False


def test_api_equivalence_resolves_resources_relative_to_original_project(
    tmp_path: Path,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    document = variant_document(reference_bytes, variants=False)
    path = document["scenarios"][0]["system"]["thermal_paths"][0]
    material = path["material"]
    document["catalog_manifests"] = [
        _write_catalog(tmp_path, "materials", "material", material)
    ]
    path["material"] = _reference("materials", material)
    project = tmp_path / "original.json"
    data = json.dumps(document).encode()
    project.write_bytes(data)
    run = analyze_project_bytes(data, source_path=project)
    assert isinstance(run, AnalysisRun)
    monkeypatch.setattr(smoke_outputs, "run_views", lambda _: ())
    monkeypatch.setattr(
        smoke_outputs,
        "export_report_pdf",
        lambda *args: SimpleNamespace(pdf_hash="sha256:" + "a" * 64),
    )
    result = smoke_outputs.create_outputs(run, data, tmp_path, source_path=project)
    assert result.result_fingerprint == run.result_fingerprint
    assert project.read_bytes() == data
    assert (tmp_path / "saved-project.json").is_file()
