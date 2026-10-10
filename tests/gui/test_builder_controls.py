import json
from copy import deepcopy
from typing import cast

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QPlainTextEdit, QToolButton
from pytestqt.qtbot import QtBot

from cryoopt.application.validate_project import validate_project_bytes
from cryoopt.gui.editors.draft_values import Draft, value_at
from cryoopt.gui.system_builder import SystemBuilder


def _builder(qtbot: QtBot, draft: Draft) -> tuple[SystemBuilder, list[Draft]]:
    builder = SystemBuilder()
    qtbot.addWidget(builder)
    builder.resize(1100, 700)
    snapshots: list[Draft] = []
    builder.draft_changed.connect(snapshots.append)
    builder.set_draft(draft)
    with qtbot.waitExposed(builder, timeout=10000):
        builder.show()
    with qtbot.waitActive(builder, timeout=10000):
        builder.raise_()
        builder.activateWindow()
    return builder, snapshots


def _line(builder: SystemBuilder, path: str) -> QLineEdit:
    assert builder.form is not None
    widget = builder.form.findChild(QLineEdit, "field:" + path)
    assert widget is not None
    return widget


def test_binding_does_not_edit_or_drop_invalid_null_missing_unknown_values(
    qtbot: QtBot,
) -> None:
    original: Draft = {
        "project_id": " untrimmed ",
        "metadata": {
            "title": "A",
            "created_at": None,
            "unknown": {"a/b": [1, "-"]},
        },
    }
    saved = deepcopy(original)
    builder, snapshots = _builder(qtbot, original)
    assert snapshots == []
    assert builder.focus_path("/metadata/title")
    title = _line(builder, "/metadata/title")
    title.selectAll()
    QTest.keyClicks(title, "Edited")
    assert original == saved
    assert snapshots[-1]["project_id"] == " untrimmed "
    metadata = cast(Draft, snapshots[-1]["metadata"])
    assert metadata["created_at"] is None and "modified_at" not in metadata
    assert metadata["unknown"] == {"a/b": [1, "-"]}
    snapshots[-1]["project_id"] = "external mutation"
    QTest.keyClicks(title, "!")
    assert snapshots[-1]["project_id"] == " untrimmed "


def test_keyboard_invalid_quantity_routes_core_diagnostic_back_to_exact_field(
    qtbot: QtBot, reference_bytes: bytes
) -> None:
    builder, snapshots = _builder(qtbot, json.loads(reference_bytes))
    path = "/scenarios/0/system/nodes/1/temperature/value"
    assert builder.focus_path(path)
    line = _line(builder, path)
    line.selectAll()
    QTest.keyClicks(line, "1e-")
    assert (
        value_at(
            snapshots[-1],
            ("scenarios", 0, "system", "nodes", 1, "temperature", "value"),
        )
        == "1e-"
    )
    QTest.keyClick(line, Qt.Key.Key_Tab)
    report = validate_project_bytes(json.dumps(snapshots[-1]).encode())
    diagnostic = next(item for item in report.diagnostics if item.path == path)
    assert builder.focus_path(diagnostic.path)
    focused = _line(builder, path)
    qtbot.waitUntil(lambda: QApplication.focusWidget() is focused, timeout=10000)
    assert focused.text() == "1e-"
    assert QApplication.focusWidget() is focused
    assert focused.accessibleName()
    assert not builder.focus_path("/scenarios/0/system/nodes/1/imaginary/value")


def test_requested_field_focus_survives_window_reactivation(
    qtbot: QtBot, reference_bytes: bytes
) -> None:
    builder, snapshots = _builder(qtbot, json.loads(reference_bytes))
    other = QLineEdit()
    qtbot.addWidget(other)
    with qtbot.waitExposed(other, timeout=10000):
        other.show()
    with qtbot.waitActive(other, timeout=10000):
        other.raise_()
        other.activateWindow()
    assert not builder.isActiveWindow()
    path = "/scenarios/0/system/nodes/1/temperature/value"
    assert builder.focus_path(path)
    focused = _line(builder, path)
    with qtbot.waitActive(builder, timeout=10000):
        builder.raise_()
        builder.activateWindow()
    qtbot.waitUntil(lambda: QApplication.focusWidget() is focused, timeout=10000)
    focused.selectAll()
    QTest.keyClicks(focused, "4.25")
    assert (
        value_at(
            snapshots[-1],
            ("scenarios", 0, "system", "nodes", 1, "temperature", "value"),
        )
        == 4.25
    )
    assert other.text() == ""


def test_explicit_null_remove_and_apply_default_are_distinct_actions(
    qtbot: QtBot, reference_bytes: bytes
) -> None:
    builder, snapshots = _builder(qtbot, json.loads(reference_bytes))
    path = "/scenarios/0/analysis_settings/reserve_threshold"
    assert builder.focus_path(path)
    assert builder.form is not None
    options = next(
        item
        for item in builder.form.findChildren(QToolButton)
        if item.accessibleName() == "Options for " + path
    )
    menu = options.menu()
    assert menu is not None
    next(
        action for action in menu.actions() if action.text() == "Set explicit null"
    ).trigger()
    assert (
        value_at(
            snapshots[-1], ("scenarios", 0, "analysis_settings", "reserve_threshold")
        )
        is None
    )
    assert builder.focus_path(path)
    assert builder.form is not None
    options = next(
        item
        for item in builder.form.findChildren(QToolButton)
        if item.accessibleName() == "Options for " + path
    )
    menu = options.menu()
    assert menu is not None
    next(
        action for action in menu.actions() if action.text().startswith("Remove field")
    ).trigger()
    settings = cast(
        Draft, value_at(snapshots[-1], ("scenarios", 0, "analysis_settings"))
    )
    assert "reserve_threshold" not in settings


def test_unknown_nested_values_and_escaped_keys_remain_reachable(qtbot: QtBot) -> None:
    builder, snapshots = _builder(qtbot, {"extensions": {"lab.values": {"a/b~c": 2.0}}})
    path = "/extensions/lab.values/a~1b~0c"
    assert builder.focus_path(path)
    line = _line(builder, path)
    line.selectAll()
    QTest.keyClicks(line, "3.5")
    assert value_at(snapshots[-1], ("extensions", "lab.values", "a/b~c")) == 3.5


def test_reference_edit_retains_authored_target_and_core_diagnostic_is_reachable(
    qtbot: QtBot, reference_bytes: bytes
) -> None:
    builder, snapshots = _builder(qtbot, json.loads(reference_bytes))
    path = "/scenarios/0/system/thermal_paths/0/node_b"
    assert builder.focus_path(path)
    line = _line(builder, path)
    line.selectAll()
    QTest.keyClicks(line, "missing-stage")
    report = validate_project_bytes(json.dumps(snapshots[-1]).encode())
    diagnostic = next(
        item for item in report.diagnostics if "unknown node" in item.message
    )
    assert builder.focus_path(diagnostic.path)
    assert builder.focus_path(path)
    line = _line(builder, path)
    assert line.text() == "missing-stage"
    line.selectAll()
    QTest.keyClicks(line, "stage-4k")
    report = validate_project_bytes(json.dumps(snapshots[-1]).encode())
    assert not any("unknown node" in item.message for item in report.diagnostics)


def test_long_authored_invalid_and_unknown_text_is_never_truncated(
    qtbot: QtBot,
) -> None:
    text = "x" * 40_000
    draft: Draft = {
        "schema_version": text,
        "extensions": {"lab.data": {"note": text + "\nend"}},
    }
    builder, snapshots = _builder(qtbot, draft)
    assert builder.focus_path("/schema_version")
    assert builder.form is not None
    line = builder.form.findChild(QLineEdit)
    assert line is not None
    assert line.text() == text
    line.end(False)
    QTest.keyClicks(line, "!")
    assert snapshots[-1]["schema_version"] == text + "!"
    assert builder.focus_path("/extensions/lab.data/note")
    assert builder.form is not None
    note = builder.form.findChild(QPlainTextEdit, "field:/extensions/lab.data/note")
    assert note is not None and note.toPlainText() == text + "\nend"
    note.selectAll()
    note.insertPlainText(text + "\nchanged")
    assert (
        value_at(snapshots[-1], ("extensions", "lab.data", "note"))
        == text + "\nchanged"
    )
