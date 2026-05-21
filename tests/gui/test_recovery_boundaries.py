from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

import pytest
from PySide6.QtWidgets import QMessageBox
from pytestqt.qtbot import QtBot
from tests.gui.test_workflow_boundaries import Desktop, wait_idle
from tests.gui.test_workflow_boundaries import desktop as desktop

from cryoopt.gui.recovery_store import (
    make_recovery,
    read_recovery,
    write_draft,
)


def _choose(
    monkeypatch: pytest.MonkeyPatch,
    label: str,
    *,
    before_click: Callable[[], None] = lambda: None,
) -> list[bool]:
    enabled: list[bool] = []

    def choose(dialog: QMessageBox) -> int:
        button = next(item for item in dialog.buttons() if item.text() == label)
        enabled.append(button.isEnabled())
        before_click()
        button.click()
        return 0

    monkeypatch.setattr(QMessageBox, "exec", choose)
    return enabled


def test_renamed_private_recovery_cannot_discard_another_copy(
    desktop: Desktop,
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = desktop.window
    store = window.recovery.store
    identity = str(uuid4())
    original = make_recovery(identity, b'{"value":"original"}', None, None)
    other = make_recovery(identity, b'{"value":"renamed"}', None, None)
    canonical = store.save(original)
    selected = store.directory / "renamed.cryodraft"
    write_draft(selected, other)
    enabled = _choose(monkeypatch, "Discard recovery copy")
    window.recovery.open_draft(str(selected))
    wait_idle(window, qtbot)
    assert enabled == [False]
    assert read_recovery(canonical) == original
    assert read_recovery(selected) == other


@pytest.mark.parametrize("external", (False, True))
def test_recovered_noncanonical_copy_cannot_cleanup_other_private_record(
    desktop: Desktop,
    qtbot: QtBot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    external: bool,
) -> None:
    window = desktop.window
    store = window.recovery.store
    identity = str(uuid4())
    original = make_recovery(identity, b'{"value":"original"}', None, None)
    other = make_recovery(identity, b'{"value":"recovered"}', None, None)
    canonical = store.save(original)
    directory = tmp_path if external else store.directory
    selected = directory / "selected.cryodraft"
    write_draft(selected, other)
    enabled = _choose(monkeypatch, "Recover copy")
    window.recovery.open_draft(str(selected))
    wait_idle(window, qtbot)
    window.recovery.timer.stop()
    assert enabled == [True]
    assert window.session.draft["value"] == "recovered"
    window.recovery.after_save()
    wait_idle(window, qtbot)
    assert read_recovery(canonical) == original
    assert read_recovery(selected) == other


def test_canonical_discard_removes_only_inspected_record(
    desktop: Desktop,
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = desktop.window
    store = window.recovery.store
    selected = store.save(make_recovery(str(uuid4()), b'{"value":1}', None, None))
    other = make_recovery(str(uuid4()), b'{"value":2}', None, None)
    untouched = store.save(other)
    enabled = _choose(monkeypatch, "Discard recovery copy")
    window.recovery.open_draft(str(selected))
    wait_idle(window, qtbot)
    assert enabled == [True]
    assert not selected.exists()
    assert read_recovery(untouched) == other


def test_changed_recovery_record_is_not_deleted_after_inspection(
    desktop: Desktop,
    qtbot: QtBot,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = desktop.window
    store = window.recovery.store
    identity = str(uuid4())
    selected = store.save(make_recovery(identity, b'{"value":1}', None, None))
    changed = make_recovery(identity, b'{"value":2}', None, None)
    enabled = _choose(
        monkeypatch,
        "Discard recovery copy",
        before_click=lambda: write_draft(selected, changed, overwrite=True),
    )
    window.recovery.open_draft(str(selected))
    wait_idle(window, qtbot)
    assert enabled == [True]
    assert read_recovery(selected) == changed
    assert len(desktop.errors) == 1
    desktop.errors.clear()
