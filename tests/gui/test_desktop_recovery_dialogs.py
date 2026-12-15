from pathlib import Path

import pytest
from PySide6.QtWidgets import QDialog, QFileDialog, QLineEdit
from pytestqt.qtbot import QtBot
from tools.desktop.dialog_watcher import DialogWatcher
from tools.desktop.recovery_dialogs import DialogChoice, RecoveryDialogs


def test_modal_show_can_drive_a_dialog_before_the_first_timer_tick(
    qtbot: QtBot,
) -> None:
    dialog = QDialog()
    qtbot.addWidget(dialog)
    dialog.setModal(True)
    watcher = DialogWatcher(dialog, dialog.accept)
    watcher.start()
    watcher._timer.blockSignals(True)
    try:
        with qtbot.waitSignal(dialog.accepted, timeout=3000):
            dialog.show()
        assert not dialog.isVisible()
    finally:
        watcher.stop()


@pytest.mark.parametrize("directory", ("", "./"))
def test_save_uses_the_actual_focused_filename_editor(
    qtbot: QtBot, tmp_path: Path, directory: str
) -> None:
    dialog = QFileDialog()
    qtbot.addWidget(dialog)
    dialog.setOption(QFileDialog.Option.DontUseNativeDialog)
    dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
    dialog.setFileMode(QFileDialog.FileMode.AnyFile)
    dialog.setModal(True)
    dialog.setWindowTitle("Save local draft")
    dialog.setDirectory(str(tmp_path))
    dialog.selectFile("project.cryodraft")
    with qtbot.waitExposed(dialog):
        dialog.show()
    with qtbot.waitActive(dialog):
        dialog.raise_()
        dialog.activateWindow()
    editor = dialog.findChild(QLineEdit, "fileNameEdit")
    assert editor is not None
    editor.setFocus()
    qtbot.waitUntil(editor.hasFocus)
    destination = f"{tmp_path}/{directory}recovered draft.cryodraft"
    driver = RecoveryDialogs(dialog)
    driver.expect(DialogChoice("Save local draft", "Save", destination))
    qtbot.waitUntil(lambda: dialog.result() == QDialog.DialogCode.Accepted)
    driver.stop()
    assert [Path(name) for name in dialog.selectedFiles()] == [Path(destination)]
    assert driver.clicked == ["Save local draft: Save"]
    assert not Path(destination).exists()
