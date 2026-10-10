import pytest
from PySide6.QtGui import QAccessible
from PySide6.QtWidgets import QLabel
from pytestqt.qtbot import QtBot
from tests.gui._export_support import prepare_result
from tests.gui.test_workflow_boundaries import Desktop
from tests.gui.test_workflow_boundaries import desktop as desktop


@pytest.mark.parametrize(
    "path",
    (
        "state_label",
        "results.status",
        "results.notices",
        "results.plot.status",
        "report.identity",
        "builder.message",
        "builder.form.collection.message",
    ),
)
def test_dynamic_labels_expose_the_complete_current_text(
    desktop: Desktop, qtbot: QtBot, reference_bytes: bytes, path: str
) -> None:
    prepare_result(desktop, qtbot, reference_bytes)
    assert desktop.window.builder.focus_path("/scenarios")
    label: object = desktop.window
    for name in path.split("."):
        label = getattr(label, name)
    assert isinstance(label, QLabel)
    accessible = QAccessible.queryAccessibleInterface(label)
    assert accessible is not None and accessible.role() == QAccessible.Role.StaticText
    assert accessible.text(QAccessible.Text.Name) == label.text()
    for text in (
        "CURRENT\ncalculation_status: complete; evidence_status: not_assessed",
        "STALE\nNo recommendation. Checksum: sha256:" + "a" * 64,
        "No current result.",
    ):
        label.setText(text)
        assert accessible.text(QAccessible.Text.Name) == text
    label.clear()
    assert accessible.text(QAccessible.Text.Name) == ""
