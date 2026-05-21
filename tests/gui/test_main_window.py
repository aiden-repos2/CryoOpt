from collections.abc import Iterator
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.contracts.run import AnalysisRun
from cryoopt.gui.main_window import MainWindow
from cryoopt.gui.project_session import ProjectSession
from cryoopt.gui.project_storage import content_hash
from cryoopt.io.project_json import load_project_json


@pytest.fixture
def window(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[MainWindow]:
    instance = MainWindow(tmp_path / "recovery")
    errors: list[str] = []
    monkeypatch.setattr(
        instance, "show_error", lambda message, details=None: errors.append(message)
    )
    monkeypatch.setattr(instance, "confirm_abandon", lambda: True)
    instance.show()
    yield instance
    instance.recovery.timer.stop()
    qtbot.waitUntil(lambda: instance.jobs.runner.pending_count == 0, timeout=20000)
    instance.close()
    qtbot.waitUntil(lambda: not instance.isVisible(), timeout=10000)
    instance.result_actions.documents.close()
    instance.deleteLater()
    assert not errors


def test_open_validate_and_analyze_matches_public_api(
    window: MainWindow,
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
) -> None:
    path = tmp_path / "project.json"
    path.write_bytes(reference_bytes)
    loaded: list[tuple[str, bool]] = []
    browser = window.results.plot.browser
    browser.loadFinished.connect(
        lambda ok: loaded.append((browser.url().toString(), ok))
    )
    window.project_actions.open_path(str(path))
    qtbot.waitUntil(lambda: window.session.source_path == str(path), timeout=10000)
    assert not window.session.dirty
    window.analysis.validate()
    qtbot.waitUntil(lambda: window.session.validation_current, timeout=10000)
    window.analysis.analyze()
    qtbot.waitUntil(lambda: window.session.result_current, timeout=20000)
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0, timeout=20000)
    outcome = window.session.result
    reference = analyze_project_bytes(reference_bytes)
    assert isinstance(outcome, AnalysisRun) and isinstance(reference, AnalysisRun)
    assert outcome.result_fingerprint == reference.result_fingerprint
    assert outcome.input.input_fingerprint == reference.input.input_fingerprint
    selected = window.results.selected_view
    assert selected is not None
    assert window.results.table.source_model.rowCount() == len(selected.rows)
    assert window.commands["report"].isEnabled()
    qtbot.waitUntil(
        lambda: any(url.startswith("file:") and ok for url, ok in loaded), timeout=20000
    )
    rendered: list[object] = []
    browser.page().runJavaScript(
        "typeof Plotly === 'object' && "
        "document.querySelector('.js-plotly-plot').data.length > 0 && "
        "document.querySelectorAll('#source-table tbody tr').length > 0",
        rendered.append,
    )
    qtbot.waitUntil(lambda: bool(rendered), timeout=10000)
    assert rendered == [True]


def test_edit_marks_result_stale_and_disables_current_report(
    window: MainWindow,
    qtbot: QtBot,
    reference_bytes: bytes,
) -> None:
    window.bind_session(ProjectSession(load_project_json(reference_bytes)))
    window.analysis.analyze()
    qtbot.waitUntil(lambda: window.session.result_current, timeout=20000)
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0, timeout=20000)
    draft = window.session.draft
    draft["extensions"] = {"note": "edited"}
    window.builder.draft_changed.emit(draft)
    assert not window.session.result_current
    assert "STALE" in window.results.status.text()
    assert not window.commands["report"].isEnabled()
    window.undo()
    assert not window.session.result_current
    assert not window.session.dirty


def test_saved_project_uses_atomic_worker_path(
    window: MainWindow,
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
) -> None:
    path = tmp_path / "project.json"
    path.write_bytes(reference_bytes)
    session = ProjectSession(load_project_json(reference_bytes))
    session.mark_saved(reference_bytes, str(path), content_hash(reference_bytes))
    window.bind_session(session)
    window.project_actions.save()
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0, timeout=20000)
    assert not window.session.dirty
    assert window.session.source_hash == content_hash(path.read_bytes())
