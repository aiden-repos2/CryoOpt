"""Inert entrypoint doubles: import order is observed without loading native Qt."""

import builtins
import importlib
import sys
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest


@dataclass
class EntryHarness:
    kind: str
    root: Path
    monkeypatch: pytest.MonkeyPatch
    events: list[str] = field(default_factory=list)
    checks: list[tuple[bool, bool]] = field(default_factory=list)
    selection: object = field(default_factory=object)
    failure: str | None = None
    import_failure: str | None = None
    exit_status: int = 0
    recovery_phase: str = "recover"
    entry: ModuleType | None = None
    workflow_arguments: tuple[object, ...] = ()

    @property
    def manifest(self) -> Path:
        return self.root / "qt-runtime.json"

    @property
    def output(self) -> Path:
        return self.root / "diagnostic"

    def fail_if_requested(self, phase: str) -> None:
        if self.failure == phase:
            from cryoopt.gui.qt_runtime_manifest import QtRuntimeError

            raise QtRuntimeError(f"injected {phase} mismatch")

    def prepare(self, path: Path) -> object:
        self.events.append("prepare")
        assert path == self.manifest
        self.fail_if_requested("prepare")
        return self.selection

    def select(
        self, path: Path | None, *, cocoa_plugin_path: Path | None = None
    ) -> object | None:
        return None if path is None else self.prepare(path)

    def verify(
        self,
        selection: object,
        *,
        after_application: bool = False,
        desktop: bool = False,
    ) -> None:
        assert selection is self.selection
        phase = (
            "desktop"
            if desktop
            else "after_application"
            if after_application
            else "base"
        )
        self.events.append(f"verify:{phase}")
        self.checks.append((after_application, desktop))
        self.fail_if_requested(phase)

    def application(self, arguments: list[str]) -> SimpleNamespace:
        self.events.append("application")
        return SimpleNamespace(
            setApplicationName=lambda name: None,
            setOrganizationName=lambda name: None,
            setApplicationVersion=lambda version: None,
            setQuitOnLastWindowClosed=lambda enabled: None,
            quit=lambda: self.events.append("quit"),
            exit=lambda status: None,
            exec=self.execute,
        )

    def execute(self) -> int:
        self.events.append("exec")
        return self.exit_status

    def window(self, recovery: Path) -> SimpleNamespace:
        assert recovery == self.root / "recovery"
        self.events.append("construct:app")
        return SimpleNamespace(
            show=lambda: self.events.append("show"),
            recovery=SimpleNamespace(inspect=lambda: self.events.append("recover")),
            project_actions=SimpleNamespace(
                open_path=lambda path: self.events.append(f"open:{path}")
            ),
        )

    def workflow(self, *arguments: object) -> SimpleNamespace:
        self.workflow_arguments = arguments
        self.events.append(f"construct:{self.kind}")
        return SimpleNamespace(
            report={"status": "stub-complete"},
            abrupt_ready=False,
            finished=SimpleNamespace(connect=lambda callback: None),
        )

    def run(self, *, full: bool = True, project: str | None = None) -> int:
        assert self.entry is not None
        arguments = ["--qt-runtime-manifest", str(self.manifest)] if full else []
        if self.kind == "app":
            if project is not None:
                arguments.append(project)
            self.monkeypatch.setattr(sys, "argv", ["cryoopt-desktop", *arguments])
            return int(self.entry.main())
        if self.kind == "smoke":
            arguments += ["--output", str(self.output)]
            if project is not None:
                arguments += ["--project", project]
        else:
            arguments += [
                "--phase",
                self.recovery_phase,
                "--directory",
                str(self.output),
                "--token",
                "token",
            ]
        return int(self.entry.main(arguments))


def make_entry(kind: str, root: Path, monkeypatch: pytest.MonkeyPatch) -> EntryHarness:
    harness = EntryHarness(kind, root, monkeypatch)

    def module(name: str, **attributes: object) -> ModuleType:
        result = ModuleType(name)
        for key, value in attributes.items():
            setattr(result, key, value)
        monkeypatch.setitem(sys.modules, name, result)
        return result

    core = module(
        "PySide6.QtCore",
        QCoreApplication=SimpleNamespace(setAttribute=lambda attribute: None),
        Qt=SimpleNamespace(
            ApplicationAttribute=SimpleNamespace(
                AA_ShareOpenGLContexts=1,
                AA_DontUseNativeDialogs=2,
            )
        ),
        QStandardPaths=SimpleNamespace(
            writableLocation=lambda location: str(root),
            StandardLocation=SimpleNamespace(AppLocalDataLocation=1),
        ),
        QTimer=SimpleNamespace(singleShot=lambda delay, callback: callback()),
    )
    widgets = module("PySide6.QtWidgets", QApplication=harness.application)
    module("PySide6", __path__=[], QtCore=core, QtWidgets=widgets)
    module("shiboken6", __path__=[])
    module("cryoopt.gui.main_window", MainWindow=harness.window)
    module("tools.desktop.smoke_workflow", SmokeWorkflow=harness.workflow)
    module("tools.desktop.recovery_workflow", RecoveryWorkflow=harness.workflow)
    imports = {
        "cryoopt.gui.main_window": "import:app",
        "tools.desktop.smoke_workflow": "import:smoke",
        "tools.desktop.recovery_workflow": "import:recovery",
    }
    original_import = builtins.__import__

    def importing(name: str, *arguments: Any, **keywords: Any) -> Any:
        if name.split(".")[0] in {"PySide6", "shiboken6"}:
            harness.events.append(f"import:{name}")
            if harness.import_failure == "base":
                raise ImportError("injected base Qt import failure")
        elif name in imports:
            harness.events.append(imports[name])
            if harness.import_failure == "desktop":
                raise ImportError("injected desktop dependency import failure")
        return original_import(name, *arguments, **keywords)

    monkeypatch.setattr(builtins, "__import__", importing)
    name = "cryoopt.gui.app" if kind == "app" else f"tools.desktop.{kind}_runtime"
    entry = importlib.import_module(name)
    harness.entry = entry
    monkeypatch.setattr(entry, "select_runtime", harness.select)
    monkeypatch.setattr(entry, "verify_runtime", harness.verify)
    if kind == "recovery":
        harness.output.mkdir()
        request = SimpleNamespace(
            directory=harness.output, destination=root / "draft", case="stub"
        )
        monkeypatch.setattr(entry, "load_request", lambda directory, token: request)
        monkeypatch.setattr(entry, "verify_ready", lambda request, **kwargs: {})
        monkeypatch.setattr(entry, "expected_draft", lambda case: object())
    return harness
