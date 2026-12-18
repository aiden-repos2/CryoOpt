import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QLabel, QPlainTextEdit, QPushButton
from pytestqt.qtbot import QtBot

from cryoopt.gui import third_party_notices as notices
from cryoopt.gui.main_window import MainWindow


def test_notice_index_resolves_source_and_frozen_roots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "src/cryoopt/gui/third_party_notices.py"
    source.parent.mkdir(parents=True)
    source.touch()
    source_index = tmp_path / "tools/desktop/notices/INDEX.md"
    source_index.parent.mkdir(parents=True)
    source_index.write_text("Source index", encoding="utf-8")
    monkeypatch.setattr(notices, "__file__", str(source))
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert notices.notice_index() == source_index

    frozen_root = tmp_path / "bundle"
    frozen_index = frozen_root / "cryoopt-notices/INDEX.md"
    frozen_index.parent.mkdir(parents=True)
    frozen_index.write_text("Bundled index", encoding="utf-8")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(frozen_root), raising=False)
    assert notices.notice_index() == frozen_index
    frozen_index.unlink()
    assert notices.notice_index() is None


def test_wheel_reads_its_own_notices(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = tmp_path / "site-packages/cryoopt"
    index = package / "resources/THIRD_PARTY_NOTICES.md"
    index.parent.mkdir(parents=True)
    index.write_text("Installed notices", encoding="utf-8")
    monkeypatch.setattr(
        notices, "__file__", str(package / "gui/third_party_notices.py")
    )
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert notices.notice_index() == index
    index.unlink()
    assert notices.notice_index() is None


def test_notice_dialog_shows_index_and_opens_notices_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, qtbot: QtBot
) -> None:
    index = tmp_path / "INDEX.md"
    index.write_text("# Third-party notices\nKnown gaps remain.", encoding="utf-8")
    monkeypatch.setattr(notices, "notice_index", lambda: index)
    opened: list[str] = []

    def open_folder(url: QUrl) -> bool:
        opened.append(url.toLocalFile())
        return True

    monkeypatch.setattr(QDesktopServices, "openUrl", open_folder)
    dialog = notices.show_third_party_notices(None)
    qtbot.addWidget(dialog)
    assert dialog.windowTitle() == "Third-Party Notices"
    body = dialog.findChild(QPlainTextEdit)
    assert body is not None and "Known gaps remain" in body.toPlainText()
    assert (
        "not establish complete license clearance"
        in dialog.findChildren(QLabel)[0].text()
    )
    button = dialog.findChild(QPushButton, "open-notices-folder")
    assert button is not None
    button.click()
    assert opened == [index.parent.as_posix()]
    dialog.close()


def test_missing_index_warns_without_open_action(
    monkeypatch: pytest.MonkeyPatch, qtbot: QtBot
) -> None:
    monkeypatch.setattr(notices, "notice_index", lambda: None)
    dialog = notices.show_third_party_notices(None)
    qtbot.addWidget(dialog)
    body = dialog.findChild(QPlainTextEdit)
    assert body is not None and "Do not redistribute" in body.toPlainText()
    assert dialog.findChild(QPushButton, "open-notices-folder") is None
    dialog.close()


def test_help_notice_action_stays_available_during_work(
    tmp_path: Path, qtbot: QtBot
) -> None:
    window = MainWindow(tmp_path / "recovery")
    qtbot.addWidget(window)
    action = window.commands["notices"]
    assert action.text() == "Third-Party &Notices…"
    window.lock_editing(True)
    assert action.isEnabled()
    action.trigger()
    dialog = window.findChild(QDialog, "third-party-notices")
    assert dialog is not None
    dialog.close()
    window.lock_editing(False)
    window.close()
