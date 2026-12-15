"""Desktop commands and keyboard shortcuts, separate from their workflows."""

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QMessageBox, QToolBar

from cryoopt.gui.third_party_notices import show_third_party_notices
from cryoopt.version import RELEASE_NAME

if TYPE_CHECKING:
    from cryoopt.gui.main_window import MainWindow


def install_menus(window: "MainWindow", diagnostics: QAction) -> dict[str, QAction]:
    groups: tuple[
        tuple[str, tuple[tuple[str, str, str, Callable[[], object]], ...]], ...
    ] = (
        (
            "&File",
            (
                ("new", "&New", "Ctrl+N", window.project_actions.new),
                (
                    "start_measurements",
                    "Start from measurements…",
                    "",
                    lambda: window.measurements.import_table("start"),
                ),
                ("open", "&Open…", "Ctrl+O", window.project_actions.open),
                (
                    "example",
                    "Open &synthetic example",
                    "",
                    lambda: window.open_example(),
                ),
                (
                    "wiring_example",
                    "Open synthetic &wiring example",
                    "",
                    lambda: window.open_example("wiring"),
                ),
                ("save", "&Save project", "Ctrl+S", window.project_actions.save),
                (
                    "save_as",
                    "Save project &as…",
                    "Ctrl+Shift+S",
                    window.project_actions.save_as,
                ),
                (
                    "convert_v2",
                    "Convert v1 project to v2…",
                    "",
                    window.project_actions.convert_to_v2,
                ),
                (
                    "draft",
                    "Save local &draft…",
                    "",
                    window.project_actions.save_draft,
                ),
                (
                    "open_study",
                    "Open saved optimization…",
                    "",
                    window.optimization.open_study,
                ),
                (
                    "save_study",
                    "Save optimization study…",
                    "",
                    window.optimization.save_study,
                ),
                ("recover", "Inspect &recovery copies…", "", window.recovery.inspect),
                ("close", "&Close", "Ctrl+W", window.close),
            ),
        ),
        (
            "&Edit",
            (
                ("undo", "&Undo", "Ctrl+Z", window.undo),
                ("redo", "&Redo", "Ctrl+Shift+Z", window.redo),
            ),
        ),
        ("&View", ()),
        (
            "&Measurements",
            (
                (
                    "temperatures",
                    "Update stage temperatures from CSV…",
                    "",
                    lambda: window.measurements.import_table("temperatures"),
                ),
                (
                    "add_stages",
                    "Add stages from CSV…",
                    "",
                    lambda: window.measurements.import_table("add"),
                ),
                (
                    "wiring",
                    "Import wiring and materials…",
                    "",
                    window.measurements.wiring,
                ),
                (
                    "loads",
                    "Add heat loads from CSV…",
                    "",
                    lambda: window.measurements.import_table("loads"),
                ),
                (
                    "baseline",
                    "Classify unassigned baseline loads…",
                    "",
                    window.measurements.baseline,
                ),
                (
                    "sweep",
                    "Attach heater sweep from CSV…",
                    "",
                    lambda: window.measurements.import_table("sweep"),
                ),
                (
                    "response",
                    "Review fit or estimate temperature…",
                    "",
                    window.measurements.response,
                ),
                ("samples", "Save sample CSVs…", "", window.measurements.samples),
            ),
        ),
        (
            "&Analysis",
            (
                ("validate", "&Validate", "Ctrl+L", window.analysis.validate),
                (
                    "analyze",
                    "&Analyze selected scenario",
                    "Ctrl+R",
                    window.analysis.analyze,
                ),
                (
                    "compare",
                    "&Compare scenarios…",
                    "Ctrl+Shift+R",
                    window.analysis.compare,
                ),
                (
                    "optimize",
                    "Optimize cable choices…",
                    "",
                    window.optimization.optimize,
                ),
                ("cancel", "&Discard pending result", "Escape", window.jobs.cancel),
            ),
        ),
        (
            "&Report",
            (
                (
                    "report",
                    "&Compose report…",
                    "Ctrl+P",
                    window.result_actions.compose_report,
                ),
                (
                    "pdf",
                    "&Export current PDF…",
                    "Ctrl+Shift+P",
                    window.result_actions.export_pdf,
                ),
            ),
        ),
        (
            "E&xport",
            (
                ("json", "Sealed result &JSON…", "", window.exports.result_json),
                (
                    "bundle",
                    "&CSV and static figure bundle…",
                    "",
                    window.exports.bundle,
                ),
                (
                    "chart",
                    "Selected &chart (PNG/SVG/HTML)…",
                    "",
                    window.exports.selected_chart,
                ),
                (
                    "export_study",
                    "Optimization tables and report…",
                    "",
                    window.exports.optimization_bundle,
                ),
            ),
        ),
        (
            "&Help",
            (
                (
                    "about",
                    "&About CryoOpt",
                    "",
                    lambda: QMessageBox.about(
                        window,
                        "About CryoOpt",
                        f"<b>{RELEASE_NAME}</b>"
                        "<p>Estimate the heat load and cooling margin at each "
                        "stage of a dilution refrigerator.</p>"
                        "<p>These steady-state estimates depend on the supplied "
                        "loads and cooling curves. They do not certify hardware "
                        "performance.</p>",
                    ),
                ),
                (
                    "notices",
                    "Third-Party &Notices…",
                    "",
                    lambda: show_third_party_notices(window),
                ),
            ),
        ),
    )
    actions: dict[str, QAction] = {}
    for title, entries in groups:
        menu = window.menuBar().addMenu(title)
        if title == "&View":
            menu.addAction(diagnostics)
        for identifier, label, shortcut, callback in entries:
            action = QAction(label, window)
            action.setObjectName(identifier)
            if identifier == "about":
                action.setMenuRole(QAction.MenuRole.AboutRole)
            if shortcut:
                action.setShortcut(QKeySequence(shortcut))
            action.triggered.connect(callback)
            menu.addAction(action)
            actions[identifier] = action
    toolbar = QToolBar("Primary project actions", window)
    toolbar.setObjectName("primary-actions")
    toolbar.setMovable(False)
    for identifier in (
        "open",
        "save",
        "validate",
        "analyze",
        "compare",
        "optimize",
        "cancel",
    ):
        toolbar.addAction(actions[identifier])
    window.addToolBar(toolbar)
    return actions
