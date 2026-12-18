"""The Windows release inventory must describe the folder users extract."""

import hashlib
import json
import sys
from pathlib import Path

import pytest
from tools.desktop import build
from tools.desktop.build_inventory import bundle_inventory, snapshot_source
from tools.desktop.windows_portable import EXAMPLES, RECORDS

ROOT = Path(__file__).resolve().parents[2]


def _notices(tmp_path: Path) -> Path:
    source = tmp_path / "notices"
    source.mkdir()
    for name in RECORDS:
        (source / name).parent.mkdir(parents=True, exist_ok=True)
        (source / name).write_bytes(b"record")
    (source / "LICENSE.txt").write_bytes(b"license")
    (source / "inventory.json").write_text(
        json.dumps(
            {
                "notices": {
                    "LICENSE.txt": {"sha256": hashlib.sha256(b"license").hexdigest()}
                }
            }
        )
    )
    (source / "native-files.json").write_text(
        json.dumps(
            [{"path": "Qt6Core.dll", "sha256": hashlib.sha256(b"Qt").hexdigest()}]
        )
    )
    return source


def test_windows_inventory_covers_the_complete_portable_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    bundle = tmp_path / "dist/CryoOpt"
    internal = bundle / "_internal"
    metadata = internal / "flexparser-1.dist-info"
    metadata.mkdir(parents=True)
    (internal / "Qt6Core.dll").write_bytes(b"Qt")
    (metadata / "DELVEWHEEL").write_bytes(b"local build path")
    (metadata / "METADATA").write_bytes(b"Name: sample\n\nDescription")
    (metadata / "LICENSE").write_bytes(b"original license")
    (bundle / "CryoOpt.exe").write_bytes(b"launcher")
    snapshot_source(ROOT, tmp_path / "source", tuple(EXAMPLES))
    build.finalize_bundle(bundle, tmp_path, _notices(tmp_path))
    inventory = json.loads((tmp_path / "bundle-files.json").read_bytes())
    assert inventory == bundle_inventory(bundle)
    assert "_internal/cryoopt-notices/native-windows/LICENSE.txt" in inventory["files"]
    assert "Examples/First slice.json" in inventory["files"]
    assert "Examples/Compare scenarios.json" in inventory["files"]
    assert "START_HERE.txt" in inventory["files"]
    assert (bundle / "LICENSE.txt").read_bytes() == (ROOT / "LICENSE").read_bytes()
    assert not (metadata / "DELVEWHEEL").exists()
    assert (metadata / "LICENSE").read_bytes() == b"original license"
    assert (metadata / "METADATA").read_bytes() == b"Name: sample\n\n"


@pytest.mark.parametrize(
    "problem", ["changed", "extra", "missing", "notice", "private", "omitted"]
)
def test_windows_inventory_rejects_mismatched_native_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, problem: str
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    bundle = tmp_path / "dist/CryoOpt"
    internal = bundle / "_internal"
    internal.mkdir(parents=True)
    notices = _notices(tmp_path)
    if problem != "missing":
        (internal / "Qt6Core.dll").write_bytes(
            b"other" if problem == "changed" else b"Qt"
        )
    if problem == "extra":
        (internal / "unexpected.pyd").write_bytes(b"new")
    if problem == "notice":
        (notices / "LICENSE.txt").write_bytes(b"changed")
    if problem == "private":
        (notices / "local.log").write_bytes(b"private")
    if problem == "omitted":
        (notices / "Chromium/mini_chromium-LICENSE.txt").unlink()
    with pytest.raises(ValueError, match="Windows"):
        build.finalize_bundle(bundle, tmp_path, notices)
    assert not (tmp_path / "bundle-files.json").exists()
