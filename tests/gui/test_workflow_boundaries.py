import json
from collections.abc import Iterator
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from threading import Event

import pytest
from PySide6.QtWidgets import QMessageBox
from pytestqt.qtbot import QtBot
from tests.integration.test_nested_catalog_loading import _reference, _write_catalog
from tests.unit._typed_fixture import variant_document

from cryoopt.application.validate_project import validate_project_bytes
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.validation import ValidationStatus
from cryoopt.gui.main_window import MainWindow
from cryoopt.gui.project_session import ProjectSession
from cryoopt.gui.project_storage import content_hash
from cryoopt.gui.recovery_store import RecoveryRecord, read_recovery
from cryoopt.gui.task_runner import TaskCompletion
from cryoopt.io.project_json import load_project_json


@dataclass
class Desktop:
    window: MainWindow
    errors: list[str]


@pytest.fixture
def desktop(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Desktop]:
    instance = MainWindow(tmp_path / "recovery")
    errors: list[str] = []
    monkeypatch.setattr(
        instance, "show_error", lambda message, details=None: errors.append(message)
    )
    monkeypatch.setattr(instance, "confirm_abandon", lambda: True)
    with qtbot.waitActive(instance, timeout=10000):
        instance.show()
        instance.activateWindow()
    yield Desktop(instance, errors)
    instance.recovery.timer.stop()
    wait_idle(instance, qtbot)
    instance.close()
    qtbot.waitUntil(lambda: not instance.isVisible(), timeout=10000)
    instance.result_actions.documents.close()
    instance.deleteLater()
    assert not errors


def wait_idle(window: MainWindow, qtbot: QtBot) -> None:
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0, timeout=20000)


def test_new_scenario_analysis_invalidates_same_generation_report(
    desktop: Desktop,
    qtbot: QtBot,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = desktop.window
    document = variant_document(reference_bytes, variants=False)
    other = deepcopy(document["scenarios"][0])
    other["scenario_id"] = "other"
    document["scenarios"].append(other)
    window.bind_session(
        ProjectSession(load_project_json(json.dumps(document).encode()))
    )
    generation = window.session.generation
    window.scenario.setCurrentText("baseline")
    window.analysis.analyze()
    wait_idle(window, qtbot)
    first = window.session.result
    assert isinstance(first, AnalysisRun) and first.input.scenario_id == "baseline"
    monkeypatch.setattr(
        QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.No
    )
    window.result_actions.compose_report()
    wait_idle(window, qtbot)
    assert window.report.document is not None
    assert window.commands["pdf"].isEnabled()

    window.scenario.setCurrentText("other")
    window.analysis.analyze()
    wait_idle(window, qtbot)
    second = window.session.result
    assert isinstance(second, AnalysisRun) and second.input.scenario_id == "other"
    assert second.checksum != first.checksum
    assert window.session.generation == generation
    assert window.session.result_current
    assert window.report.document is None
    assert window.report_generation is None
    assert not window.commands["pdf"].isEnabled()


def test_failed_save_as_preserves_files_and_presents_destination_diagnostics(
    desktop: Desktop,
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
) -> None:
    window = desktop.window
    original = tmp_path / "original"
    original.mkdir()
    document = variant_document(reference_bytes, variants=False)
    thermal_path = document["scenarios"][0]["system"]["thermal_paths"][0]
    material = thermal_path["material"]
    document["catalog_manifests"] = [
        _write_catalog(original, "materials", "material", material)
    ]
    thermal_path["material"] = _reference("materials", material)
    data = json.dumps(document).encode()
    source = original / "project.json"
    source.write_bytes(data)
    catalog = original / "materials.json"
    catalog_bytes = catalog.read_bytes()
    session = ProjectSession(load_project_json(data))
    session.mark_saved(data, str(source), content_hash(data))
    window.bind_session(session)
    window.analysis.validate()
    wait_idle(window, qtbot)
    previous = session.validation
    assert previous is not None and previous.status is ValidationStatus.VALID

    destination = tmp_path / "new-location" / "project.json"
    destination.parent.mkdir()
    expected = validate_project_bytes(
        session.data, source_path=destination, source_name=destination.name
    )
    assert expected.status is ValidationStatus.RESOURCE_ERROR
    completions: list[TaskCompletion] = []
    window.jobs.runner.completed.connect(completions.append)
    window.project_actions._save(str(destination), None, False)
    wait_idle(window, qtbot)
    assert len(desktop.errors) == 1
    desktop.errors.clear()
    assert len(completions) == 1
    failure = completions[0].failure
    assert failure is not None and failure.expected
    assert failure.validation_report is not None
    assert failure.validation_report.diagnostics == expected.diagnostics
    table = window.diagnostics.table
    displayed: list[tuple[str, str]] = []
    for index in range(table.topLevelItemCount()):
        item = table.topLevelItem(index)
        assert item is not None
        displayed.append((item.text(1), item.text(2)))
    assert displayed == [(item.code, item.path) for item in expected.diagnostics]
    assert source.read_bytes() == data
    assert catalog.read_bytes() == catalog_bytes
    assert not destination.exists()
    assert session.source_path == str(source)
    assert session.source_hash == content_hash(data)
    assert not session.dirty
    assert session.validation is previous


def test_older_recovery_completion_does_not_claim_new_draft_is_saved(
    desktop: Desktop,
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = desktop.window
    store = window.recovery.store
    original_save = store.save
    started, release = Event(), Event()

    def delayed_save(record: RecoveryRecord) -> Path:
        started.set()
        assert release.wait(10)
        return original_save(record)

    monkeypatch.setattr(store, "save", delayed_save)
    window._edited({"schema_version": 1, "value": "first"})
    window.recovery.save_copy()
    qtbot.waitUntil(started.is_set)
    try:
        window._edited({"schema_version": 1, "value": "newer"})
        window.recovery.timer.stop()
        assert window.recovery_status.text() == "Recovery copy pending"
    finally:
        release.set()
    wait_idle(window, qtbot)
    assert window.recovery_status.text() == "Recovery copy pending"
    stored = read_recovery(store.entries()[0])
    assert load_project_json(stored.data)["value"] == "first"
    assert window.session.draft["value"] == "newer"
    window.recovery.save_copy()
    wait_idle(window, qtbot)
    assert window.recovery_status.text() == "Recovery copy saved locally"
    assert load_project_json(read_recovery(store.entries()[0]).data)["value"] == "newer"
