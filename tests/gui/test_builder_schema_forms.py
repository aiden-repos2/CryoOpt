from copy import deepcopy
from typing import cast

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QInputDialog, QMessageBox, QPushButton
from pytestqt.qtbot import QtBot

from cryoopt.gui.editors.draft_values import Draft, DraftEdit
from cryoopt.gui.editors.object_form import ObjectForm
from cryoopt.gui.editors.schema import ProjectSchema, initial_value
from cryoopt.gui.editors.type_choices import TypeChooser
from cryoopt.gui.system_builder import SystemBuilder


def test_every_schema_object_property_has_present_and_missing_controls(
    qtbot: QtBot,
) -> None:
    schemas = ProjectSchema()
    definitions = schemas.root["$defs"]
    for name, definition in definitions.items():
        if not definition.get("properties"):
            continue
        schemas.root = {"$defs": definitions, **definition}
        values: Draft = {
            key: initial_value(schemas.choices(field)[0])
            for key, field in definition["properties"].items()
        }
        values["unknown_field"] = {"preserved": [None, "-"]}
        for document in ({}, values):
            before = deepcopy(document)
            form = ObjectForm(schemas, document, ())
            qtbot.addWidget(form)
            changes: list[DraftEdit] = []
            form.edit_requested.connect(changes.append)
            for key in definition["properties"]:
                assert (key,) in form.fields, (name, key)
                assert form.fields[(key,)].accessibleName(), (name, key)
            assert document == before and changes == []
            form.close()


def test_pattern_map_uses_the_matching_declared_value_schema() -> None:
    schemas = ProjectSchema()
    versions = schemas.root["$defs"]["ModelPolicy"]["properties"]["model_versions"]
    assert schemas.field(versions, "SM-CBL-001")["type"] == "string"
    assert schemas.field(versions, "unrecognized") == {}


def test_collection_reordering_keeps_references_and_duplicate_add_is_visible(
    qtbot: QtBot,
) -> None:
    draft: Draft = {
        "extensions": {"lab.data": {"value": "kept"}},
        "scenarios": [{"scenario_id": "a"}, {"scenario_id": "b"}],
    }
    builder = SystemBuilder()
    qtbot.addWidget(builder)
    builder.set_draft(draft)
    changes: list[Draft] = []
    builder.draft_changed.connect(changes.append)
    assert builder.focus_path("/scenarios")
    assert builder.form is not None and builder.form.collection is not None
    collection = builder.form.collection
    selected = collection.tree.topLevelItem(1)
    assert selected is not None
    collection.tree.setCurrentItem(selected)
    next(button for button in collection.buttons if button.text() == "Move up").click()
    assert changes[-1]["scenarios"] == [{"scenario_id": "b"}, {"scenario_id": "a"}]
    assert changes[-1]["extensions"] == draft["extensions"]
    assert builder.focus_path("/extensions/lab.data")
    assert builder.form is not None and builder.form.collection is not None
    collection = builder.form.collection
    QTest.keyClicks(collection.key_entry, "value")
    menu = collection.add.menu()
    assert menu is not None
    previous_count = len(changes)
    next(action for action in menu.actions() if action.text() == "Text").trigger()
    assert len(changes) == previous_count
    assert "already exists" in collection.message.text()


def test_variant_change_previews_removals_and_cancel_preserves_draft(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    schemas = ProjectSchema()
    schema = schemas.root["$defs"]["SystemDefinition"]["properties"]["thermal_paths"][
        "items"
    ]
    value: Draft = {
        "kind": "conductive_support",
        "node_a": "warm",
        "node_b": "cold",
        "count": 7,
        "unknown": "retain unless explicitly confirmed",
    }
    chooser = TypeChooser(schemas, schema, (), value)
    qtbot.addWidget(chooser)
    changes: list[DraftEdit] = []
    chooser.edit_requested.connect(changes.append)
    chooser.combo.setCurrentIndex(1)
    assert changes == []
    button = chooser.findChild(QPushButton)
    assert button is not None
    prompts: list[str] = []

    def cancel(*args: object) -> QMessageBox.StandardButton:
        prompts.append(str(args[2]))
        return QMessageBox.StandardButton.Cancel

    monkeypatch.setattr(QMessageBox, "question", cancel)
    button.click()
    assert changes == []
    assert "count" in prompts[0] and "unknown" in prompts[0]
    monkeypatch.setattr(
        QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Apply
    )
    button.click()
    replacement = cast(Draft, changes[-1].value)
    assert replacement["node_a"] == "warm" and replacement["node_b"] == "cold"
    assert "unknown" not in replacement
    assert value["unknown"] == "retain unless explicitly confirmed"


def test_explicit_untyped_boolean_does_not_equal_integer_one(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    chooser = TypeChooser(ProjectSchema(), {}, ("extensions", "lab.value"), 1)
    qtbot.addWidget(chooser)
    changes: list[DraftEdit] = []
    chooser.edit_requested.connect(changes.append)
    chooser.combo.setCurrentText("Boolean")
    monkeypatch.setattr(QInputDialog, "getItem", lambda *args, **kwargs: ("true", True))
    monkeypatch.setattr(
        QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Apply
    )
    button = chooser.findChild(QPushButton)
    assert button is not None
    button.click()
    assert len(changes) == 1 and changes[0].value is True
