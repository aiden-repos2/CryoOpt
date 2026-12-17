import importlib.metadata as metadata
import json
import os
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
from tools.desktop import build
from tools.desktop.build import build_command
from tools.desktop.build_inventory import bundle_inventory, file_hash, write_json
from tools.desktop.linux_check import pytest_command
from tools.desktop.lock_wheels import wheel_requirements
from tools.desktop.pyinstaller_policy import PYINSTALLER_EXCLUDES
from tools.desktop.verify_bundle import isolated_environment


def _versioned_source(snapshot: Path, version: str = "0.1.0a2") -> None:
    package = snapshot / "src/cryoopt"
    package.mkdir(parents=True)
    (snapshot / "pyproject.toml").write_text(
        f'[project]\nversion = "{version}"\n', encoding="utf-8"
    )
    (package / "version.py").write_text(
        f'__version__ = "{version}"\n', encoding="utf-8"
    )


def test_bundle_inventory_preserves_links_and_rejects_external_targets(
    tmp_path: Path,
) -> None:
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    target = bundle / "binary"
    target.write_bytes(b"frozen payload")
    (bundle / "alias").symlink_to("binary")
    inventory = bundle_inventory(bundle)
    assert inventory == {
        "bytes": len(b"frozen payload"),
        "files": {
            "alias": {"symlink": "binary"},
            "binary": {"sha256": file_hash(target), "bytes": len(b"frozen payload")},
        },
    }
    (bundle / "escape").symlink_to(tmp_path / "outside")
    with pytest.raises(ValueError, match="escapes"):
        bundle_inventory(bundle)


@pytest.mark.parametrize("root", ["Contents/Resources", "_internal"])
def test_bundle_rejects_install_metadata_with_build_paths(
    tmp_path: Path, root: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "win32" if root == "_internal" else "darwin")
    bundle = tmp_path / "CryoOpt"
    metadata_dir = bundle / root / "cryoopt-0.1.0a4.dist-info"
    metadata_dir.mkdir(parents=True)
    origin = metadata_dir / "direct_url.json"
    origin.write_text(json.dumps({"url": tmp_path.as_uri()}))
    with pytest.raises(ValueError, match=r"direct_url\.json"):
        build.finalize_bundle(bundle, tmp_path)
    assert not (tmp_path / "bundle-files.json").exists()
    assert origin.is_file()
    origin.unlink()
    (metadata_dir / "METADATA").write_text("Name: cryoopt")
    build.finalize_bundle(bundle, tmp_path)
    assert (tmp_path / "bundle-files.json").is_file()


def test_inventory_refuses_to_overwrite_evidence(tmp_path: Path) -> None:
    path = tmp_path / "evidence.json"
    write_json(path, {"value": "retained"})
    with pytest.raises(FileExistsError):
        write_json(path, {"value": "replacement"})
    assert "retained" in path.read_text()


def test_frozen_environment_drops_checkout_and_sandbox_overrides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in (
        "PYTHONPATH",
        "VIRTUAL_ENV",
        "QT_PLUGIN_PATH",
        "QTWEBENGINE_DISABLE_SANDBOX",
    ):
        monkeypatch.setenv(name, "unwanted")
    environment = isolated_environment(tmp_path, "offscreen")
    assert all(
        name not in environment
        for name in (
            "PYTHONPATH",
            "VIRTUAL_ENV",
            "QT_PLUGIN_PATH",
            "QTWEBENGINE_DISABLE_SANDBOX",
        )
    )
    assert environment["QT_QPA_PLATFORM"] == "offscreen"
    assert environment["MPLCONFIGDIR"] == str(tmp_path / "matplotlib")


def test_build_command_uses_snapshot_and_complete_optional_resources(
    tmp_path: Path,
) -> None:
    command = build_command(tmp_path / "source", tmp_path, ("pyside6",))
    assert "--onedir" in command and "--onefile" not in command
    assert str(tmp_path / "source/src") in command
    assert {"cryoopt", "plotly", "reportlab", "pyside6"} <= set(command)
    excluded = [
        command[index + 1]
        for index, argument in enumerate(command)
        if argument == "--exclude-module"
    ]
    assert excluded == list(PYINSTALLER_EXCLUDES)
    assert "readline" in excluded
    development_roots = (
        "_pytest hypothesis iniconfig librt mypy mypy_extensions pandas pluggy py "
        "pygments pytest setuptools sortedcontainers"
    )
    assert set(development_roots.split()) <= set(excluded)


@pytest.mark.parametrize(("platform", "suffix"), [("darwin", "icns"), ("win32", "ico")])
def test_desktop_build_takes_its_icon_from_the_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, platform: str, suffix: str
) -> None:
    from PIL import Image

    source = Path(__file__).resolve().parents[2]
    monkeypatch.setattr(sys, "platform", platform)
    build.prepare_icon(source, tmp_path)
    command = build_command(source, tmp_path, ())
    icon = command[command.index("--icon") + 1]
    assert icon == str(tmp_path / f"CryoOpt.{suffix}")
    with Image.open(icon) as image:
        assert image.format == suffix.upper()
        assert image.width == image.height >= 256
        alpha = image.convert("RGBA").getchannel("A")
        assert alpha.getpixel((0, 0)) == 0
        assert alpha.getpixel((image.width // 2, image.height // 2)) == 255


def test_matching_cryoopt_version_prepares_runtime_notices_without_new_imports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    snapshot = tmp_path / "source"
    output = tmp_path / "output"
    output.mkdir()
    _versioned_source(snapshot)
    notice_source = snapshot / "tools/desktop/notices"
    notice_source.mkdir(parents=True)
    index = b"# Internal candidate\n\nRedistribution status: incomplete.\n"
    (notice_source / "INDEX.md").write_bytes(index)
    events: list[str] = []

    def dependencies(
        destination: Path, supplemental: Path, *, cryoopt_license: Path
    ) -> tuple[str, ...]:
        assert destination == output / "notices"
        assert supplemental == snapshot / "tools/desktop/notices"
        assert cryoopt_license == snapshot / "LICENSE"
        destination.mkdir()
        events.append("dependencies")
        return ("cryoopt", "pyside6")

    def runtime(destination: Path) -> dict[str, object]:
        assert destination == output / "notices/runtime"
        assert destination.parent.is_dir()
        destination.mkdir()
        (destination / "LICENSE.txt").write_bytes(b"exact provider text\r\n")
        events.append("runtime")
        return {"status": "partial"}

    monkeypatch.setattr(build, "dependency_notices", dependencies)
    monkeypatch.setattr(build, "collect_runtime_notices", runtime)
    installed_version = Mock(return_value="0.1.0a2")
    monkeypatch.setattr(metadata, "version", installed_version)
    packages = build.prepare_notices(snapshot, output)
    installed_version.assert_called_once_with("cryoopt")
    assert events == ["dependencies", "runtime"]
    assert packages == ("cryoopt", "pyside6")
    assert (output / "notices/INDEX.md").read_bytes() == index
    command = build_command(snapshot, output, packages)
    assert command[command.index("--add-data") + 1] == (
        str(output / "notices") + os.pathsep + "cryoopt-notices"
    )
    copied_metadata = [
        command[index + 1]
        for index, argument in enumerate(command)
        if argument == "--copy-metadata"
    ]
    assert copied_metadata == list(packages)
    files = bundle_inventory(output / "notices")["files"]
    assert isinstance(files, dict)
    assert "runtime/LICENSE.txt" in files


def test_stale_installed_cryoopt_stops_before_creating_notices(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    snapshot = tmp_path / "source"
    output = tmp_path / "output"
    output.mkdir()
    _versioned_source(snapshot, "0.1.0a3")
    monkeypatch.setattr(metadata, "version", lambda _: "0.1.0a2")
    dependencies = Mock(side_effect=AssertionError("notices must not be created"))
    runtime = Mock(side_effect=AssertionError("runtime notices must not be created"))
    monkeypatch.setattr(build, "dependency_notices", dependencies)
    monkeypatch.setattr(build, "collect_runtime_notices", runtime)

    with pytest.raises(
        ValueError, match="Archived CryoOpt source version differs"
    ) as raised:
        build.prepare_notices(snapshot, output)

    assert str(raised.value) == (
        "Archived CryoOpt source version differs from the installed "
        "distribution: source=0.1.0a3, installed=0.1.0a2"
    )
    dependencies.assert_not_called()
    runtime.assert_not_called()
    assert not (output / "notices").exists()


def test_runtime_notice_permission_error_stops_build_preparation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    notice_source = tmp_path / "source/tools/desktop/notices"
    _versioned_source(tmp_path / "source")
    notice_source.mkdir(parents=True)
    (notice_source / "INDEX.md").write_text("incomplete\n")

    def dependencies(destination: Path, _: Path, **__: Path) -> tuple[str, ...]:
        destination.mkdir()
        return ("cryoopt",)

    monkeypatch.setattr(build, "dependency_notices", dependencies)
    monkeypatch.setattr(metadata, "version", lambda _: "0.1.0a2")

    def denied(destination: Path) -> dict[str, object]:
        raise PermissionError("notice source denied")

    monkeypatch.setattr(build, "collect_runtime_notices", denied)
    with pytest.raises(PermissionError, match="source denied"):
        build.prepare_notices(tmp_path / "source", tmp_path)


@pytest.mark.parametrize("platform", ("linux", "darwin"))
def test_final_inventory_includes_native_notices_only_on_linux(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, platform: str
) -> None:
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (tmp_path / "notices").mkdir()
    (bundle / "binary").write_bytes(b"unchanged binary")
    calls: list[tuple[Path, Path, Path]] = []

    def collect(source: Path, toc: Path, destination: Path) -> dict[str, object]:
        calls.append((source, toc, destination))
        destination.mkdir()
        (destination / "copyright").write_bytes(b"exact upstream notice\n")
        write_json(destination / "inventory.json", {"status": "partial"})
        return {"status": "partial"}

    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(build, "collect_native_notices", collect)
    build.finalize_bundle(bundle, tmp_path)
    actual = json.loads((tmp_path / "bundle-files.json").read_text())
    assert actual == bundle_inventory(bundle)
    assert (bundle / "binary").read_bytes() == b"unchanged binary"
    target = bundle / "_internal/cryoopt-notices/native-linux"
    if platform == "linux":
        assert calls == [
            (
                bundle,
                tmp_path / "work/CryoOpt/Analysis-00.toc",
                tmp_path / "notices/native-linux",
            )
        ]
        assert (target / "copyright").read_bytes() == b"exact upstream notice\n"
        assert (
            "_internal/cryoopt-notices/native-linux/inventory.json" in actual["files"]
        )
    else:
        assert calls == [] and not target.exists()


def test_wheel_lock_contains_exact_hash_and_rejects_version_ambiguity(
    tmp_path: Path,
) -> None:
    wheel = tmp_path / "example_pkg-1.0-py3-none-any.whl"
    wheel.write_bytes(b"example wheel")
    assert (
        wheel_requirements(tmp_path) == f"example-pkg==1.0 --hash={file_hash(wheel)}\n"
    )
    (tmp_path / "example_pkg-2.0-py3-none-any.whl").write_bytes(b"another version")
    with pytest.raises(ValueError, match="multiple versions"):
        wheel_requirements(tmp_path)


def test_native_notice_publication_rejects_an_escaping_bundle_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle = tmp_path / "bundle"
    (bundle / "_internal").mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (bundle / "_internal/cryoopt-notices").symlink_to(outside)
    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(ValueError, match="destination escapes"):
        build.finalize_bundle(bundle, tmp_path)
    assert not list(outside.iterdir())
    assert not (tmp_path / "notices").exists()
    assert not (tmp_path / "bundle-files.json").exists()


@pytest.mark.parametrize("version", ("3.12", "3.13"))
def test_linux_test_files_stay_off_the_host_mount(tmp_path: Path, version: str) -> None:
    output = tmp_path / "output" / f"desktop-py{version}"
    workspace = tmp_path / "workspace"
    python = f"/opt/py{version}/bin/python"
    core = pytest_command(python, output, workspace, gui=False)
    assert core == [
        python,
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:pytest-qt",
        "--ignore=tests/gui",
        "--junitxml",
        str(output / "source-tests.xml"),
        "--basetemp",
        str(workspace / "pytest"),
    ]
    assert pytest_command(python, output, workspace, gui=True) == [
        "xvfb-run",
        "-a",
        "dbus-run-session",
        "--",
        "sh",
        "-ec",
        'openbox --sm-disable & exec "$@"',
        "cryoopt-desktop",
        python,
        "-m",
        "pytest",
        "-q",
        "tests/gui",
        "--junitxml",
        str(output / "gui-tests.xml"),
        "--basetemp",
        str(workspace / "pytest-gui"),
    ]
    assert not output.exists()
    assert not workspace.exists()
