from pathlib import Path

import pytest
from tools.desktop.build import build_command
from tools.desktop.build_inventory import bundle_inventory, file_hash, write_json
from tools.desktop.linux_check import pytest_command
from tools.desktop.lock_wheels import wheel_requirements
from tools.desktop.verify_bundle import isolated_environment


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


@pytest.mark.parametrize("version", ("3.12", "3.13"))
def test_linux_test_scratch_stays_inside_the_fresh_cell(
    tmp_path: Path, version: str
) -> None:
    output = tmp_path / f"desktop-py{version}"
    python = f"/opt/py{version}/bin/python"
    assert pytest_command(python, output) == [
        "xvfb-run",
        "-a",
        python,
        "-m",
        "pytest",
        "-q",
        "--junitxml",
        str(output / "source-tests.xml"),
        "--basetemp",
        str(output / "pytest"),
    ]
    assert not output.exists()
