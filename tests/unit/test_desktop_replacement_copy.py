import json
import shutil
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
from tests.unit._desktop_workspace_fixture import LAUNCHER
from tests.unit._desktop_workspace_fixture import owned_workspace as owned_workspace
from tests.unit.test_desktop_replacement import _bundle
from tools.desktop import verify_bundle
from tools.desktop.build_inventory import bundle_inventory


def test_altered_previous_installation_is_rejected_before_smoke(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    previous = _bundle(tmp_path / "previous", b"previous original")
    current = _bundle(tmp_path / "current", b"current original")
    output = tmp_path / "verification"
    copytree = shutil.copytree

    def altered_copy(source: Path, destination: Path, *, symlinks: bool) -> Path:
        result = copytree(source, destination, symlinks=symlinks)
        (destination / LAUNCHER).write_bytes(b"altered installation")
        return result

    smoke = Mock()
    monkeypatch.setattr(shutil, "copytree", altered_copy)
    monkeypatch.setattr(verify_bundle, "smoke", smoke)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "verify",
            "--bundle",
            str(current),
            "--upgrade-from",
            str(previous),
            "--output",
            str(output),
        ],
    )

    assert verify_bundle.main() == 1

    smoke.assert_not_called()
    report = json.loads((output / "verification.json").read_text())
    assert report["status"] == "failed"
    assert report["previous_installed_copy_matches"] is False
    assert report["previous_bundle_path"] == str(previous)
    assert json.loads(
        (output / "previous-tested-bundle.json").read_text()
    ) == bundle_inventory(previous)
    assert "installed copy differs from the previous bundle" in report["error"]
    assert report.get("removed_from_install_path") is not True
    assert report["temporary_install_cleaned"] is False
    assert report["workspace_retained"] is True
    assert Path(report["workspace"]).is_dir()
    assert (previous / LAUNCHER).read_bytes() == b"previous original"
    assert (current / LAUNCHER).read_bytes() == b"current original"
