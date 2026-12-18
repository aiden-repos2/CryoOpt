"""Exercise Windows bundle paths without claiming a native Windows build."""

import os
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
from tools.desktop.build import build_command
from tools.desktop.build_inventory import source_revision
from tools.desktop.matched_packaging import build_environment
from tools.desktop.verify_bundle import bundle_executable


def test_windows_build_uses_console_launcher_and_shared_resources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    command = build_command(tmp_path / "source", tmp_path / "build", ("cryoopt",))
    assert "--onedir" in command
    assert "--windowed" not in command
    assert "--osx-bundle-identifier" not in command
    assert {"cryoopt", "plotly", "reportlab"} <= set(command)
    assert command[-1] == str(tmp_path / "source/tools/desktop/launcher.py")


def test_archived_build_can_require_explicit_revision_without_git_installed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    launch = Mock(side_effect=FileNotFoundError("git is not installed"))
    monkeypatch.setattr("tools.desktop.build_inventory.subprocess.run", launch)
    assert source_revision(tmp_path) == {"revision": None, "dirty": None}
    launch.assert_called_once_with(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True
    )


def test_windows_bundle_requires_the_exe_launcher(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    old_name = tmp_path / "CryoOpt"
    old_name.write_bytes(b"Wrong launcher name")
    old_name.chmod(0o755)
    with pytest.raises(ValueError, match="executable CryoOpt launcher"):
        bundle_executable(tmp_path)
    executable = tmp_path / "CryoOpt.exe"
    executable.write_bytes(b"Synthetic Windows launcher")
    executable.chmod(0o755)
    assert bundle_executable(tmp_path) == executable


def test_windows_release_launcher_is_windowed_with_the_project_icon(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    source = Path(__file__).resolve().parents[2]
    command = build_command(source, tmp_path, ("cryoopt",), windowed=True)
    assert "--windowed" in command
    assert "--osx-bundle-identifier" not in command
    assert command[command.index("--icon") + 1] == str(tmp_path / "CryoOpt.ico")
    assert command[-1] == str(source / "tools/desktop/launcher.py")


def test_windows_freeze_does_not_collect_dlls_from_unrelated_apps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    system = tmp_path / "Windows"
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("SYSTEMROOT", str(system))
    monkeypatch.setenv("PATH", str(tmp_path / "unrelated-app"))
    env = build_environment(tmp_path / "source", tmp_path)
    assert env["PATH"].split(os.pathsep) == [
        str(Path(sys.executable).parent),
        sys.base_prefix,
        str(system / "System32"),
        str(system),
    ]
    assert os.environ["PATH"] == str(tmp_path / "unrelated-app")
