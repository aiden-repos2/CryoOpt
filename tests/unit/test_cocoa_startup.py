"""Optional desktop selection rejects mismatches before a project window exists."""

import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import cast

import pytest
from tests.unit._cocoa_fixture import CocoaFixture
from tests.unit._cocoa_fixture import cocoa_fixture as cocoa_fixture
from tests.unit._cocoa_runtime_fixture import FakeQt
from tests.unit._cocoa_runtime_fixture import fake_qt as fake_qt

from cryoopt.gui import app, cocoa_runtime


@pytest.fixture
def startup_events(
    cocoa_fixture: CocoaFixture, fake_qt: FakeQt, monkeypatch: pytest.MonkeyPatch
) -> list[str]:
    events: list[str] = []
    fake_qt.core.QCoreApplication.setAttribute = lambda unused: None
    fake_qt.core.Qt = SimpleNamespace(
        ApplicationAttribute=SimpleNamespace(AA_ShareOpenGLContexts=1)
    )
    fake_qt.core.QStandardPaths = SimpleNamespace(
        writableLocation=lambda unused: str(cocoa_fixture.path.parent),
        StandardLocation=SimpleNamespace(AppLocalDataLocation=1),
    )
    fake_qt.core.QTimer = SimpleNamespace(
        singleShot=lambda unused, callback: callback()
    )

    def execute() -> int:
        events.append("exec")
        return 0

    def application(unused: list[str]) -> SimpleNamespace:
        events.append("application")
        return SimpleNamespace(
            setApplicationName=lambda name: None,
            setOrganizationName=lambda name: None,
            setApplicationVersion=lambda version: None,
            quit=lambda: events.append("quit"),
            exec=execute,
        )

    def window(path: Path) -> SimpleNamespace:
        assert path == cocoa_fixture.path.parent / "recovery"
        events.append("window")
        return SimpleNamespace(
            show=lambda: events.append("show"),
            recovery=SimpleNamespace(inspect=lambda: events.append("recover")),
            project_actions=SimpleNamespace(
                open_path=lambda path: events.append(f"open:{path}")
            ),
        )

    prepare = cocoa_runtime.prepare_cocoa_plugin
    verify = cocoa_runtime.verify_cocoa_plugin

    def checked_prepare(path: Path) -> cocoa_runtime.CocoaSelection:
        events.append("prepare")
        return prepare(path)

    def checked_verify(selection: cocoa_runtime.CocoaSelection) -> None:
        events.append("verify")
        verify(selection)

    fake_qt.widgets.QApplication = application
    monkeypatch.setitem(
        sys.modules,
        "cryoopt.gui.main_window",
        cast(ModuleType, SimpleNamespace(MainWindow=window)),
    )
    monkeypatch.setattr(cocoa_runtime, "prepare_cocoa_plugin", checked_prepare)
    monkeypatch.setattr(cocoa_runtime, "verify_cocoa_plugin", checked_verify)
    monkeypatch.setattr(
        cocoa_runtime, "_cocoa_class_image", lambda: cocoa_fixture.plugin.resolve()
    )
    return events


@pytest.mark.parametrize("project", (None, "authored-project.cryodraft"))
def test_explicit_selection_order_preserves_project_or_recovery_startup(
    cocoa_fixture: CocoaFixture,
    startup_events: list[str],
    monkeypatch: pytest.MonkeyPatch,
    project: str | None,
) -> None:
    arguments = ["cryoopt-desktop", "--cocoa-plugin-manifest", str(cocoa_fixture.path)]
    if project:
        arguments.append(project)
    monkeypatch.setattr(sys, "argv", arguments)
    assert app.main() == 0
    assert startup_events == [
        "prepare",
        "application",
        "verify",
        "window",
        "show",
        f"open:{project}" if project else "recover",
        "exec",
    ]


def test_no_option_preserves_original_startup(
    startup_events: list[str], fake_qt: FakeQt, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "argv", ["cryoopt-desktop"])
    assert app.main() == 0
    assert startup_events == ["application", "window", "show", "recover", "exec"]
    assert fake_qt.paths == ["/original/plugins"]


def test_manifest_failure_never_creates_application_or_window(
    cocoa_fixture: CocoaFixture,
    startup_events: list[str],
    fake_qt: FakeQt,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cocoa_fixture.plugin.write_bytes(b"changed")
    monkeypatch.setattr(
        sys,
        "argv",
        ["cryoopt-desktop", "--cocoa-plugin-manifest", str(cocoa_fixture.path)],
    )
    assert app.main() == 2
    assert startup_events == ["prepare"]
    assert fake_qt.paths == ["/original/plugins"]
    assert "Cocoa plugin SHA-256 mismatch" in capsys.readouterr().err


def test_loaded_stock_image_exits_and_restores_paths_before_window(
    cocoa_fixture: CocoaFixture,
    startup_events: list[str],
    fake_qt: FakeQt,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        cocoa_runtime, "_cocoa_class_image", lambda: Path("/stock/libqcocoa.dylib")
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["cryoopt-desktop", "--cocoa-plugin-manifest", str(cocoa_fixture.path)],
    )
    assert app.main() == 2
    assert startup_events == ["prepare", "application", "verify", "quit"]
    assert fake_qt.paths == ["/original/plugins"]
    assert "refusing fallback" in capsys.readouterr().err


@pytest.mark.parametrize("version", (False, True))
def test_headless_and_version_imports_do_not_load_qt(version: bool) -> None:
    script = """
import sys
import cryoopt
from cryoopt import analyze_project_file, validate_project_file
from cryoopt.gui import app
from cryoopt.gui import cocoa_runtime
if sys.argv[1] == 'version':
    sys.argv = ['cryoopt-desktop', '--version']
    try:
        app.main()
    except SystemExit as error:
        assert error.code == 0
assert not any(name == 'PySide6' or name.startswith('PySide6.') for name in sys.modules)
assert 'shiboken6' not in sys.modules
"""
    result = subprocess.run(
        [sys.executable, "-B", "-c", script, "version" if version else "import"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
