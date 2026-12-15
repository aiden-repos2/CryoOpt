"""Native appearance evidence; palette ratios do not prove rendered contrast."""

import json
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible, QPalette
from PySide6.QtWidgets import QApplication, QLineEdit
from pytestqt.qtbot import QtBot
from tests.gui._export_support import prepare_result
from tests.gui._native_appearance_support import native_desktop, snapshot
from tests.gui.test_workflow_boundaries import wait_idle

from cryoopt.gui.session_status import SessionStatusBar

FIELD = "/scenarios/0/system/nodes/1/temperature/value"
ROLE = QPalette.ColorRole


@pytest.mark.parametrize("scheme", (Qt.ColorScheme.Light, Qt.ColorScheme.Dark))
@pytest.mark.parametrize("scale", (1, 2))
def test_native_cocoa_appearance_controls(
    qapp: QApplication,
    qtbot: QtBot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    reference_bytes: bytes,
    scheme: Qt.ColorScheme,
    scale: int,
) -> None:
    hints = qapp.styleHints()
    with native_desktop(qapp, qtbot, tmp_path, monkeypatch, scheme, scale) as desktop:
        window = desktop.window
        prepare_result(desktop, qtbot, reference_bytes)
        window.pages.setCurrentWidget(window.builder)
        assert window.builder.focus_path(FIELD)
        field = window.builder.findChild(QLineEdit, "field:" + FIELD)
        assert field is not None and field.accessibleName()
        field.setFocus()
        field.selectAll()
        window.show_message("Native appearance check: complete read-only status.")
        status = window.statusBar()
        assert isinstance(status, SessionStatusBar)
        assert status.message.accessibleName()
        assert window.recovery_status.accessibleName()
        snapshots = [snapshot(window, tmp_path / "builder.png")]

        window.pages.setCurrentWidget(window.results)
        window.results.tabs.setCurrentWidget(window.results.table)
        window.results.table.selectRow(0)
        window.results.table.setFocus()
        assert (
            QAccessible.queryAccessibleInterface(window.results.status).text(
                QAccessible.Text.Name
            )
            == window.results.status.text()
        )
        snapshots.append(snapshot(window, tmp_path / "results.png"))

        window.result_actions.compose_report()
        wait_idle(window, qtbot)
        document = window.report.document
        assert document is not None
        section = next(
            index for index, item in enumerate(document.sections) if item.tables
        )
        window.pages.setCurrentWidget(window.report)
        window.report.sections.setCurrentIndex(section)
        window.report.tabs.setCurrentIndex(1)
        window.report.table.selectRow(0)
        window.report.table.setFocus()
        assert (
            QAccessible.queryAccessibleInterface(window.report.identity).text(
                QAccessible.Text.Name
            )
            == window.report.identity.text()
        )
        snapshots.append(snapshot(window, tmp_path / "report.png"))
        diagnostic_pairs = ["ButtonText/Button", "Text/AlternateBase"]
        evidence = {
            "check": "native-cocoa-appearance-controls",
            "scope": "Native palette pairs; rendered contrast needs visual inspection.",
            "diagnostic_only_pairs": diagnostic_pairs,
            "requested_scheme": scheme.name,
            "effective_scheme": hints.colorScheme().name,
            "qt_platform": qapp.platformName(),
            "style": qapp.style().objectName(),
            "font_scale": scale,
            "window_size": (window.width(), window.height()),
            "pages": snapshots,
        }
        print(json.dumps(evidence, sort_keys=True))
        assert not desktop.errors
        assert all(
            ratio >= 4.5
            for snapshot in snapshots
            for control in snapshot["controls"]
            for pair, ratio in control["contrast"].items()
            if pair.split(":")[1] not in diagnostic_pairs
        ), evidence


def test_native_cocoa_live_appearance_switch(
    qapp: QApplication,
    qtbot: QtBot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    reference_bytes: bytes,
) -> None:
    hints = qapp.styleHints()
    with native_desktop(
        qapp, qtbot, tmp_path, monkeypatch, Qt.ColorScheme.Light
    ) as desktop:
        window = desktop.window
        prepare_result(desktop, qtbot, reference_bytes)
        window.pages.setCurrentWidget(window.builder)
        assert window.builder.focus_path(FIELD)
        field = window.builder.findChild(QLineEdit, "field:" + FIELD)
        assert field is not None and field.isVisible()
        button = window.builder.up
        assert button.isVisible() and button.isEnabled()
        snapshots = []
        for index, scheme in enumerate(
            (Qt.ColorScheme.Light, Qt.ColorScheme.Dark, Qt.ColorScheme.Light)
        ):
            hints.setColorScheme(scheme)

            def scheme_applied(requested: Qt.ColorScheme = scheme) -> bool:
                return hints.colorScheme() == requested

            qtbot.waitUntil(scheme_applied, timeout=10000)
            qapp.processEvents()
            qtbot.wait(50)
            field.setFocus()
            field.selectAll()
            state = snapshot(window, tmp_path / f"switch-{index}-{scheme.name}.png")
            state["effective_scheme"] = hints.colorScheme().name
            state["colors"] = {
                name: widget.palette().color(QPalette.ColorGroup.Active, role).name()
                for name, widget, role in (
                    ("field_text", field, ROLE.Text),
                    ("field_base", field, ROLE.Base),
                    ("button_text", button, ROLE.ButtonText),
                    ("button", button, ROLE.Button),
                    ("window_text", window, ROLE.WindowText),
                    ("window", window, ROLE.Window),
                )
            }
            snapshots.append(state)
        evidence = {"check": "native-cocoa-live-switch", "states": snapshots}
        print(json.dumps(evidence, sort_keys=True))
        light, dark, restored = (snapshot["colors"] for snapshot in snapshots)
        assert not desktop.errors
        assert all(light[name] != dark[name] for name in light), evidence
        assert restored == light, evidence
