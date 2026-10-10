from pathlib import Path

from PySide6.QtWidgets import QDialog, QFileDialog, QLineEdit
from pytestqt.qtbot import QtBot
from tools.desktop.recovery_dialogs import DialogChoice, RecoveryDialogs


def test_save_uses_the_actual_focused_filename_editor(
    qtbot: QtBot, tmp_path: Path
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
    destination = str(tmp_path / "recovered draft.cryodraft")
    driver = RecoveryDialogs(dialog)
    driver.expect(DialogChoice("Save local draft", "Save", destination))
    qtbot.waitUntil(lambda: dialog.result() == QDialog.DialogCode.Accepted)
    driver.stop()
    assert dialog.selectedFiles() == [destination]
    assert driver.clicked == ["Save local draft: Save"]
    assert not Path(destination).exists()
