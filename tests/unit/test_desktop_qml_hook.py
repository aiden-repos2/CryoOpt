import runpy
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest
from tools.desktop.build import build_command
from tools.desktop.build_inventory import source_inventory
from tools.desktop.qt_runtime import _keep_plugin

ROOT = Path(__file__).resolve().parents[2]
HOOKS = ROOT / "tools/desktop/hooks"


def test_build_uses_snapshot_owned_qml_hook(tmp_path: Path) -> None:
    snapshot = tmp_path / "source snapshot"
    command = build_command(snapshot, tmp_path / "bundle", ())
    assert command.count("--additional-hooks-dir") == 1
    assert command[command.index("--additional-hooks-dir") + 1] == str(
        snapshot / "tools/desktop/hooks"
    )
    assert "PySide6.QtQml" not in command
    assert "PySide6.QtQuick" not in command


@pytest.mark.parametrize("separator", ("/", "\\"))
def test_windows_plugin_selection_retains_platform_and_filters_unused_modules(
    separator: str,
) -> None:
    def binary(category: str, name: str) -> tuple[str, str]:
        destination = separator.join(("PySide6", "plugins", category))
        source = f"C:{separator}wheel{separator}{destination}{separator}{name}"
        return source, destination

    assert _keep_plugin(binary("platforms", "qwindows.dll"))
    assert _keep_plugin(binary("imageformats", "qjpeg.dll"))
    assert _keep_plugin(binary("imageformats", "qpdfpreview.dll"))
    assert not _keep_plugin(binary("imageformats", "qpdf.dll"))
    assert not _keep_plugin(
        binary("platforminputcontexts", "qtvirtualkeyboardplugin.dll")
    )
    assert not _keep_plugin(binary("qmltooling", "qmldbg_tcp.dll"))


@pytest.mark.parametrize(
    "relative",
    (
        "tools/desktop/hooks/hook-PySide6.QtQml.py",
        "tools/desktop/hooks/hook-PySide6.QtGui.py",
        "tools/desktop/qt_runtime.py",
    ),
)
def test_runtime_hooks_are_part_of_the_hashed_build_source(relative: str) -> None:
    assert source_inventory(ROOT)[relative] == (ROOT / relative).read_bytes()


@pytest.mark.parametrize("module", ("QtQml", "QtGui"))
@pytest.mark.parametrize("suffix", (".dylib", ".so"))
def test_hooks_filter_unused_plugins_before_returning_binary_dependencies(
    monkeypatch: pytest.MonkeyPatch,
    module: str,
    suffix: str,
) -> None:
    hook = HOOKS / f"hook-PySide6.{module}.py"
    imports = [
        "PySide6.QtCore",
        "PySide6.QtNetwork",
        "PySide6.QtQml",
        "PySide6.QtQuick",
        "PySide6.QtWebEngineCore",
    ]
    plugin_root = "/wheel/PySide6/Qt/plugins"
    destination = "PySide6/Qt/plugins"
    retained = [
        ("QtQml.framework/QtQml", "PySide6/Qt/lib"),
        ("libQt6Quick.so.6", "PySide6/Qt/lib"),
        ("QtWebEngineCore.framework/QtWebEngineCore", "PySide6/Qt/lib"),
        ("QtVirtualKeyboard.framework/QtVirtualKeyboard", "PySide6/Qt/lib"),
        (
            f"{plugin_root}/platforminputcontexts/libibusplatforminputcontextplugin{suffix}",
            f"{destination}/platforminputcontexts",
        ),
        (
            f"{plugin_root}/platforminputcontexts/libfcitxplatforminputcontextplugin{suffix}",
            f"{destination}/platforminputcontexts",
        ),
        (f"{plugin_root}/platforms/libqcocoa{suffix}", f"{destination}/platforms"),
        (f"{plugin_root}/platforms/libqxcb{suffix}", f"{destination}/platforms"),
        (f"{plugin_root}/imageformats/libqjpeg{suffix}", f"{destination}/imageformats"),
        (
            f"{plugin_root}/imageformats/libqpdfpreview{suffix}",
            f"{destination}/imageformats",
        ),
        (
            f"{plugin_root}/platforminputcontexts/libqtvirtualkeyboardplugin-extra{suffix}",
            f"{destination}/platforminputcontexts",
        ),
    ]
    excluded = [
        (
            f"{plugin_root}/platforminputcontexts/libqtvirtualkeyboardplugin{suffix}",
            f"{destination}/platforminputcontexts",
        ),
        (
            f"{plugin_root}/qmltooling/libqmldbg_quick3dprofiler{suffix}",
            f"{destination}/qmltooling",
        ),
        (
            f"{plugin_root}/qmltooling/libqmldbg_tcp{suffix}",
            f"{destination}/qmltooling",
        ),
        (f"{plugin_root}/imageformats/libqpdf{suffix}", f"{destination}/imageformats"),
    ]
    binaries = [*retained[:4], *excluded, *retained[4:]]
    data = [("qtdeclarative_en.qm", "PySide6/Qt/translations")]
    dependencies = Mock(return_value=(imports, binaries, data))
    plugins = Mock(side_effect=AssertionError("unused QML plugins were collected"))
    for name in ("PyInstaller", "PyInstaller.utils", "PyInstaller.utils.hooks"):
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    qt = ModuleType("PyInstaller.utils.hooks.qt")
    monkeypatch.setattr(qt, "add_qt6_dependencies", dependencies, raising=False)
    monkeypatch.setattr(
        qt,
        "pyside6_library_info",
        SimpleNamespace(collect_qtqml_files=plugins),
        raising=False,
    )
    monkeypatch.setitem(sys.modules, qt.__name__, qt)

    result = runpy.run_path(str(hook))

    dependencies.assert_called_once_with(str(hook))
    plugins.assert_not_called()
    assert result["hiddenimports"] is imports
    assert result["binaries"] == retained
    assert binaries == [*retained[:4], *excluded, *retained[4:]]
    assert result["datas"] is data
