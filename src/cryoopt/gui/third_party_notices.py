"""Show the notice index shipped with this desktop copy."""

import sys
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

_INDEX_LIMIT = 256 * 1024
_UNAVAILABLE = (
    "Third-party notices are unavailable in this copy. Do not redistribute it."
)


def notice_index() -> Path | None:
    if getattr(sys, "frozen", False):
        bundle_root = getattr(sys, "_MEIPASS", None)
        if not isinstance(bundle_root, str):
            return None
        root = Path(bundle_root) / "cryoopt-notices"
        index = root / "INDEX.md"
    else:
        package = Path(__file__).resolve().parents[1]
        root = package / "resources"
        index = root / "THIRD_PARTY_NOTICES.md"
        if package.parent.name == "src":
            source = package.parent.parent / "tools/desktop/notices"
            if (source / "INDEX.md").is_file():
                root = source
                index = root / "INDEX.md"
    if not index.is_file() or not index.resolve().is_relative_to(root.resolve()):
        return None
    return index


def show_third_party_notices(parent: QWidget | None) -> QDialog:
    dialog = QDialog(parent)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    dialog.setObjectName("third-party-notices")
    dialog.setWindowTitle("Third-Party Notices")
    dialog.setMinimumSize(620, 400)
    layout = QVBoxLayout(dialog)
    index = notice_index()
    try:
        if index is None:
            raise OSError("Missing notice index")
        with index.open("rb") as stream:
            data = stream.read(_INDEX_LIMIT + 1)
        if len(data) > _INDEX_LIMIT:
            raise OSError("Oversized notice index")
        content = data.decode("utf-8")
    except (OSError, UnicodeError):
        index = None
        content = _UNAVAILABLE

    summary_text = _UNAVAILABLE
    if index is not None:
        summary_text = (
            "Check the dependencies and notices for the copy you plan to share. "
            "It does not establish complete license clearance."
        )
    summary = QLabel(summary_text)
    summary.setWordWrap(True)
    layout.addWidget(summary)
    details = QPlainTextEdit(content)
    details.setObjectName("third-party-notice-index")
    details.setAccessibleName("Third-party notice index")
    details.setReadOnly(True)
    layout.addWidget(details)
    if index is not None:
        open_button = QPushButton("Open notices folder")
        open_button.setObjectName("open-notices-folder")

        def open_folder() -> None:
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(index.parent))):
                summary.setText(
                    "The notices folder could not be opened. Read the index here."
                )

        open_button.clicked.connect(open_folder)
        layout.addWidget(open_button)
    close_button = QPushButton("Close")
    close_button.clicked.connect(dialog.close)
    layout.addWidget(close_button)
    dialog.open()
    return dialog
