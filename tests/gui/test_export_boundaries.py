import os
from pathlib import Path

import pytest
from PySide6.QtWidgets import QFileDialog, QInputDialog
from pytestqt.qtbot import QtBot
from tests.gui._export_support import choose_bundle, choose_file, prepare_result
from tests.gui.test_workflow_boundaries import Desktop, wait_idle
from tests.gui.test_workflow_boundaries import desktop as desktop

from cryoopt.contracts.run import AnalysisRun
from cryoopt.gui.project_session import ProjectSession
from cryoopt.gui.project_storage import content_hash


@pytest.mark.parametrize("command", ("json", "bundle", "chart"))
@pytest.mark.parametrize("state", ("missing", "stale"))
def test_export_commands_reject_missing_or_stale_results(
    desktop: Desktop,
    qtbot: QtBot,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    state: str,
) -> None:
    window = desktop.window
    if state == "stale":
        prepare_result(desktop, qtbot, reference_bytes)
        window.session.edit({"schema_version": 1})
        window.refresh_state()

    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("unavailable exports must not open file dialogs")

    monkeypatch.setattr(QFileDialog, "getSaveFileName", forbidden)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", forbidden)
    assert not window.commands[command].isEnabled()
    operation = {
        "json": window.exports.result_json,
        "bundle": window.exports.bundle,
        "chart": window.exports.selected_chart,
    }[command]
    operation()
    assert len(desktop.errors) == 1
    desktop.errors.clear()
    assert window.jobs.runner.pending_count == 0


@pytest.mark.parametrize("command", ("json", "chart"))
@pytest.mark.parametrize("cancel_dialog", (False, True))
def test_file_export_cancellation_never_replaces_destination(
    desktop: Desktop,
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    cancel_dialog: bool,
) -> None:
    prepare_result(desktop, qtbot, reference_bytes)
    destination = tmp_path / ("result.json" if command == "json" else "chart.png")
    destination.write_bytes(b"original")
    choose_file(monkeypatch, destination, confirm=False, cancelled=cancel_dialog)
    desktop.window.commands[command].trigger()
    assert desktop.window.jobs.runner.pending_count == 0
    assert destination.read_bytes() == b"original"


@pytest.mark.parametrize("cancel_folder", (False, True))
def test_bundle_dialog_cancellation_does_not_write(
    desktop: Desktop,
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
    cancel_folder: bool,
) -> None:
    prepare_result(desktop, qtbot, reference_bytes)
    destination = tmp_path / "bundle"
    destination.mkdir()
    choose_bundle(monkeypatch, destination, accepted=False)
    if cancel_folder:
        monkeypatch.setattr(
            QFileDialog, "getExistingDirectory", lambda *args, **kwargs: ""
        )
    desktop.window.commands["bundle"].trigger()
    assert desktop.window.jobs.runner.pending_count == 0
    assert not tuple(destination.iterdir())


@pytest.mark.parametrize("command", ("json", "chart"))
def test_export_failure_preserves_existing_destination(
    desktop: Desktop,
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
) -> None:
    prepare_result(desktop, qtbot, reference_bytes)
    destination = tmp_path / ("result.json" if command == "json" else "chart.png")
    destination.write_bytes(b"original")
    choose_file(monkeypatch, destination)

    def fail_replace(source: Path, target: Path) -> None:
        raise OSError("synthetic disk failure")

    monkeypatch.setattr(os, "replace", fail_replace)
    desktop.window.commands[command].trigger()
    wait_idle(desktop.window, qtbot)
    assert len(desktop.errors) == 1 and "synthetic disk failure" in desktop.errors[0]
    desktop.errors.clear()
    assert destination.read_bytes() == b"original"
    assert not tuple(tmp_path.glob(f".{destination.name}.*"))
    assert not desktop.window.write_locked


def test_nonempty_bundle_is_rejected_without_replacing_files(
    desktop: Desktop,
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prepare_result(desktop, qtbot, reference_bytes)
    destination = tmp_path / "bundle"
    destination.mkdir()
    marker = destination / "original.csv"
    marker.write_bytes(b"original")
    choose_bundle(monkeypatch, destination)
    desktop.window.commands["bundle"].trigger()
    wait_idle(desktop.window, qtbot)
    assert len(desktop.errors) == 1
    desktop.errors.clear()
    assert tuple(destination.iterdir()) == (marker,)
    assert marker.read_bytes() == b"original"


@pytest.mark.parametrize("command", ("json", "chart"))
@pytest.mark.parametrize("symlink", (False, True))
def test_exports_never_replace_open_project_even_with_chart_filename(
    desktop: Desktop,
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    symlink: bool,
) -> None:
    prepare_result(desktop, qtbot, reference_bytes)
    window = desktop.window
    source = tmp_path / "project.png"
    source.write_bytes(window.session.data)
    original = source.read_bytes()
    window.session.mark_saved(original, str(source), content_hash(original))
    destination = source
    if symlink:
        destination = tmp_path / "linked.png"
        destination.symlink_to(source)
    choose_file(monkeypatch, destination)
    window.commands[command].trigger()
    wait_idle(window, qtbot)
    assert len(desktop.errors) == 1
    desktop.errors.clear()
    assert source.read_bytes() == original
    assert window.session.source_path == str(source)
    assert not window.session.dirty
    if symlink:
        assert destination.is_symlink()


@pytest.mark.parametrize("command", ("json", "bundle", "chart"))
@pytest.mark.parametrize("change", ("session", "generation", "result"))
def test_dialog_time_state_changes_invalidate_captured_export(
    desktop: Desktop,
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    change: str,
) -> None:
    prepare_result(desktop, qtbot, reference_bytes)
    window = desktop.window
    destination = tmp_path / ("chart.png" if command == "chart" else "result.json")
    choose_file(monkeypatch, destination)
    choose_bundle(monkeypatch, destination)

    def changed_dialog(*args: object, **kwargs: object) -> str | tuple[str, str]:
        if change == "session":
            window.bind_session(ProjectSession({"schema_version": 1}))
        elif change == "generation":
            window.session.edit({"schema_version": 1})
        else:
            result = window.session.result
            assert isinstance(result, AnalysisRun)
            window.session.finish(
                window.session.request("analyze"), result.model_copy()
            )
        return str(destination) if command == "bundle" else (str(destination), "")

    method = "getExistingDirectory" if command == "bundle" else "getSaveFileName"
    monkeypatch.setattr(QFileDialog, method, changed_dialog)
    monkeypatch.setattr(
        QInputDialog, "getItem", lambda *args, **kwargs: ("CSV tables", True)
    )
    window.commands[command].trigger()
    wait_idle(window, qtbot)
    assert len(desktop.errors) == 1 and "changed" in desktop.errors[0]
    desktop.errors.clear()
    assert not destination.exists()
