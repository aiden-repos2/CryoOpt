import runpy
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest
from tools.desktop.build import build_command
from tools.desktop.build_inventory import file_hash, source_inventory

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / "tools/desktop/hooks/hook-PySide6.QtQml.py"


def test_build_uses_snapshot_owned_qml_hook(tmp_path: Path) -> None:
    snapshot = tmp_path / "source snapshot"
    command = build_command(snapshot, tmp_path / "bundle", ())
    assert command.count("--additional-hooks-dir") == 1
    assert command[command.index("--additional-hooks-dir") + 1] == str(
        snapshot / "tools/desktop/hooks"
    )
    assert "PySide6.QtQml" not in command
    assert "PySide6.QtQuick" not in command


def test_qml_hook_is_part_of_the_hashed_build_source() -> None:
    assert source_inventory(ROOT)[HOOK.relative_to(ROOT).as_posix()] == file_hash(HOOK)


def test_qml_hook_preserves_runtime_collection_without_sweeping_plugins(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    imports = ["PySide6.QtCore", "PySide6.QtNetwork"]
    binaries = [("QtQml.framework/QtQml", "PySide6/Qt/lib")]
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

    result = runpy.run_path(str(HOOK))

    dependencies.assert_called_once_with(str(HOOK))
    plugins.assert_not_called()
    assert result["hiddenimports"] is imports
    assert result["binaries"] is binaries
    assert result["datas"] is data
