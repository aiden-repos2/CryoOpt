"""The Finder version and exact Python version must stay in agreement."""

import json
import plistlib
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
from tools.desktop import verify_bundle
from tools.desktop.bundle_version import (
    source_bundle_versions,
    verified_bundle_version,
    version_standard_bundle,
)


def _source(snapshot: Path, project: str, runtime: str) -> None:
    (snapshot / "src/cryoopt").mkdir(parents=True)
    (snapshot / "pyproject.toml").write_text(f'[project]\nversion = "{project}"\n')
    (snapshot / "src/cryoopt/version.py").write_text(f'__version__ = "{runtime}"\n')


def _app(root: Path, finder: str, exact: str) -> Path:
    bundle = root / "CryoOpt.app"
    executable = bundle / "Contents/MacOS/CryoOpt"
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"fake executable")
    executable.chmod(0o700)
    with (bundle / "Contents/Info.plist").open("wb") as destination:
        plistlib.dump(
            {
                "CFBundleShortVersionString": finder,
                "CryoOptPackageVersion": exact,
            },
            destination,
        )
    return bundle


def test_source_snapshot_drives_both_mac_version_fields(tmp_path: Path) -> None:
    _source(tmp_path, "0.1.0a1", "0.1.0a1")
    assert source_bundle_versions(tmp_path) == ("0.1.0a1", "0.1.0")
    (tmp_path / "src/cryoopt/version.py").write_text('__version__ = "0.1.0a2"\n')
    with pytest.raises(ValueError, match="source and project versions differ"):
        source_bundle_versions(tmp_path)


@pytest.mark.parametrize(
    ("finder", "exact"),
    (("0.0.0", "0.0.0"), ("0.0.0", "0.1.0a1"), ("0.1.1", "0.1.0a1")),
)
def test_bundle_rejects_default_or_mismatched_finder_version(
    tmp_path: Path, finder: str, exact: str
) -> None:
    with pytest.raises(ValueError, match="bundle version does not match"):
        verified_bundle_version(_app(tmp_path, finder, exact))


def test_verifier_matches_plist_to_running_package_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle = _app(tmp_path, "0.1.0", "0.1.0a1")
    output = tmp_path / "verification"
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    smoke = Mock(return_value=0)
    monkeypatch.setattr(verify_bundle, "smoke", smoke)
    monkeypatch.setattr(
        verify_bundle,
        "_read_smoke",
        lambda _: ({"packages": {"cryoopt": "0.1.0a2"}}, object()),
    )
    monkeypatch.setattr(verify_bundle, "create_workspace", lambda *_: workspace)
    monkeypatch.setattr(verify_bundle, "finish_workspace", lambda *_, **__: None)
    monkeypatch.setattr(
        sys,
        "argv",
        ["verify", "--bundle", str(bundle), "--output", str(output)],
    )
    assert verify_bundle.main() == 1
    smoke.assert_called_once()
    report = json.loads((output / "verification.json").read_text())
    assert report["status"] == "failed"
    assert "bundle version differs from its runtime" in report["error"]


def test_verifier_rejects_pyinstaller_default_before_launch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle = _app(tmp_path, "0.0.0", "0.1.0a1")
    output = tmp_path / "verification"
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    smoke = Mock()
    monkeypatch.setattr(verify_bundle, "smoke", smoke)
    monkeypatch.setattr(verify_bundle, "create_workspace", lambda *_: workspace)
    monkeypatch.setattr(verify_bundle, "finish_workspace", lambda *_, **__: None)
    monkeypatch.setattr(
        sys,
        "argv",
        ["verify", "--bundle", str(bundle), "--output", str(output)],
    )
    assert verify_bundle.main() == 1
    smoke.assert_not_called()
    report = json.loads((output / "verification.json").read_text())
    assert report["status"] == "failed"
    assert "bundle version does not match" in report["error"]


def test_standard_bundle_uses_the_source_version_before_signing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _source(tmp_path, "0.1.0a4", "0.1.0a4")
    app = _app(tmp_path, "0.0.0", "")
    commands: list[list[str]] = []

    def run(args: list[str], *, check: bool) -> None:
        assert check and args[-1] == str(app)
        assert verified_bundle_version(app) == "0.1.0a4"
        commands.append(args)

    monkeypatch.setattr("tools.desktop.bundle_version.subprocess.run", run)
    version_standard_bundle(tmp_path, app)
    assert len(commands) == 2
    assert "--sign" in commands[0] and "--verify" in commands[1]
