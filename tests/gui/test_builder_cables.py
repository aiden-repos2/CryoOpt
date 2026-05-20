import json
from copy import deepcopy
from typing import cast

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QComboBox, QLineEdit, QPlainTextEdit, QToolButton
from pytestqt.qtbot import QtBot

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.contracts.run import AnalysisRun
from cryoopt.gui.editors.draft_values import (
    MISSING,
    Draft,
    DraftPath,
    pointer,
    value_at,
)
from cryoopt.gui.system_builder import SystemBuilder
from cryoopt.io.project_json import load_system_project
from cryoopt.json_types import JsonValue


class GuidedEditor:
    """Exercise displayed controls; never call internal draft mutation methods."""

    def __init__(self, qtbot: QtBot, draft: Draft) -> None:
        self.qtbot = qtbot
        self.draft = deepcopy(draft)
        self.builder = SystemBuilder()
        qtbot.addWidget(self.builder)
        self.builder.set_draft(draft)
        self.builder.draft_changed.connect(self._changed)
        self.builder.resize(1100, 750)
        self.builder.show()

    def _changed(self, draft: Draft) -> None:
        self.draft = draft

    def enter(self, path: DraftPath, value: JsonValue) -> None:
        current = value_at(self.draft, path)
        if current is MISSING:
            self._add_field(path, value)
        if isinstance(value, dict):
            for key, child in value.items():
                self.enter((*path, key), child)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                self._append(path, child)
                self.enter((*path, index), child)
        else:
            self._scalar(path, value)

    def _add_field(self, path: DraftPath, value: JsonValue) -> None:
        self.builder.focus_path(pointer(path))
        form = self.builder.form
        assert form is not None
        field = form.findChild(QToolButton, "field:" + pointer(path))
        if field is not None:
            menu = field.menu()
            assert menu is not None
            self._choose(menu.actions(), value)
            return
        assert self.builder.focus_path(pointer(path[:-1]))
        form = self.builder.form
        assert form is not None and form.collection is not None
        QTest.keyClicks(form.collection.key_entry, str(path[-1]))
        menu = form.collection.add.menu()
        assert menu is not None
        self._choose(menu.actions(), value)

    def _append(self, path: DraftPath, value: JsonValue) -> None:
        assert self.builder.focus_path(pointer(path))
        form = self.builder.form
        assert form is not None and form.collection is not None
        menu = form.collection.add.menu()
        assert menu is not None
        self._choose(menu.actions(), value)

    @staticmethod
    def _choose(actions: object, value: JsonValue) -> None:
        from PySide6.QtGui import QAction

        choices = cast(list[QAction], actions)
        if isinstance(value, dict):
            tag = next(
                (
                    str(value[key]).replace("_", " ")
                    for key in ("kind", "source_kind", "model_kind")
                    if key in value
                ),
                None,
            )
            selected = next(
                (action for action in choices if action.text() == tag), choices[0]
            )
        else:
            selected = choices[0]
        selected.trigger()

    def _scalar(self, path: DraftPath, value: JsonValue) -> None:
        assert self.builder.focus_path(pointer(path))
        form = self.builder.form
        assert form is not None
        control = form.fields.get(path)
        if control is None and form.collection is not None:
            control = form.collection.fields.get(path)
        if isinstance(control, QComboBox):
            control = control.lineEdit()
        assert isinstance(control, (QLineEdit, QPlainTextEdit)), pointer(path)
        control.selectAll()
        text = str(value).lower() if isinstance(value, bool) else str(value)
        QTest.keyClicks(control, text)


def test_complete_custom_cable_is_created_only_through_guided_controls(
    qtbot: QtBot, reference_bytes: bytes
) -> None:
    editor = GuidedEditor(qtbot, json.loads(reference_bytes))
    cable: Draft = {
        "cable_id": "lab-cable",
        "model_id": "SM-CBL-001",
        "model_version": "1.0.0",
        "count": 1,
        "construction": {
            "source_kind": "inline",
            "record_id": "lab-construction",
            "record_version": "1.0.0",
            "origin_note": "Synthetic researcher-entered construction for a UI test.",
            "source_conditions": ["Conceptual test, not physical reference data."],
            "subject": "Custom laboratory wire",
            "constituents": [
                {
                    "constituent_id": "conductor",
                    "multiplicity": 1,
                    "cross_section": {"value": 1e-8, "unit": "m^2"},
                    "material": {
                        "source_kind": "inline",
                        "record_id": "lab-material",
                        "record_version": "1.0.0",
                        "origin_note": "Synthetic property entered by the researcher.",
                        "source_conditions": ["Constant property for this test only."],
                        "subject": "Custom material",
                        "conductivity_model": {
                            "model_kind": "constant",
                            "conductivity": {"value": 0.1, "unit": "W/(m*K)"},
                            "temperature_domain": {
                                "minimum": {"value": 4.0, "unit": "K"},
                                "maximum": {"value": 300.0, "unit": "K"},
                            },
                        },
                        "provenance": {
                            "citations": [
                                {
                                    "citation": "Lab record 7 (synthetic UI fixture)",
                                    "source_type": "laboratory",
                                }
                            ]
                        },
                    },
                }
            ],
        },
        "anchors": [
            {"node_id": "ambient", "path_position": {"value": 0.0, "unit": "m"}},
            {"node_id": "stage-4k", "path_position": {"value": 1.0, "unit": "m"}},
        ],
        "thermalization_assumptions": ["Each anchor is an ideal intercept."],
    }
    editor.enter(("model_policy", "model_versions", "SM-CBL-001"), "1.0.0")
    collection = ("scenarios", 0, "system", "cable_assemblies")
    editor._append(collection, cable)
    editor.enter((*collection, 0), cable)

    assert value_at(editor.draft, (*collection, 0)) == cable
    source = json.dumps(editor.draft).encode()
    project = load_system_project(source)
    assert project.scenarios[0].system.cable_assemblies[0].cable_id == "lab-cable"
    result = analyze_project_bytes(source)
    assert isinstance(result, AnalysisRun)
    assert result.status.calculation_status.value == "complete"
    construction = cast(Draft, cable["construction"])
    assert "density" not in cast(
        Draft, cast(list[JsonValue], construction["constituents"])[0]
    )
    assert (
        "phase_velocity" not in construction and "attenuation_rate" not in construction
    )
