"""Real popup activation and selection preserve blank-project draft edits."""

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QToolButton
from pytestqt.qtbot import QtBot

from cryoopt.gui.editors.draft_values import Draft
from cryoopt.gui.system_builder import SystemBuilder


def _choose(button: QToolButton, text: str, *, keyboard: bool) -> None:
    menu = button.menu()
    assert menu is not None
    action = next(item for item in menu.actions() if item.text() == text)

    def select() -> None:
        assert menu.isVisible()
        if keyboard:
            for _ in range(len(menu.actions()) + 1):
                if menu.activeAction() is action:
                    break
                QTest.keyClick(menu, Qt.Key.Key_Down)
            assert menu.activeAction() is action
            QTest.keyClick(menu, Qt.Key.Key_Return)
        else:
            QTest.mouseClick(
                menu,
                Qt.MouseButton.LeftButton,
                pos=menu.actionGeometry(action).center(),
            )

    QTimer.singleShot(100, select)
    if keyboard:
        button.setFocus()
        QTest.keyClick(button, Qt.Key.Key_Space)
    else:
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)


@pytest.mark.parametrize("keyboard", (False, True))
def test_blank_builder_add_value_popups_edit_root_and_nested_fields(
    qtbot: QtBot, keyboard: bool
) -> None:
    builder = SystemBuilder()
    qtbot.addWidget(builder)
    builder.resize(1100, 750)
    builder.show()
    changes: list[Draft] = []
    builder.draft_changed.connect(changes.append)
    for path, choice in (
        ("/metadata", "ProjectMetadata"),
        ("/metadata/title", "Title"),
    ):
        assert builder.focus_path(path)
        assert builder.form is not None
        button = builder.form.findChild(QToolButton, "field:" + path)
        assert button is not None
        _choose(button, choice, keyboard=keyboard)
        qtbot.waitUntil(lambda: bool(changes))
    assert changes[-1] == {"metadata": {"title": ""}}


@pytest.mark.parametrize("keyboard", (False, True))
def test_builder_collection_popup_selects_an_explicit_load_type(
    qtbot: QtBot, keyboard: bool
) -> None:
    builder = SystemBuilder()
    qtbot.addWidget(builder)
    builder.set_draft({"scenarios": [{"system": {"heat_sources": []}}]})
    builder.resize(1100, 750)
    builder.show()
    changes: list[Draft] = []
    builder.draft_changed.connect(changes.append)
    assert builder.focus_path("/scenarios/0/system/heat_sources")
    assert builder.form is not None and builder.form.collection is not None
    _choose(builder.form.collection.add, "fixed", keyboard=keyboard)
    qtbot.waitUntil(lambda: bool(changes))
    assert changes[-1] == {
        "scenarios": [{"system": {"heat_sources": [{"kind": "fixed"}]}}]
    }
