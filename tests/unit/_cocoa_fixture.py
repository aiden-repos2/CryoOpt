"""Synthetic bytes and metadata; these tests never load a native plugin."""

import json
from dataclasses import dataclass
from pathlib import Path

import pytest

from cryoopt.gui.cocoa_manifest import QT_LIBRARIES, QTBASE_REVISION, file_sha256


@dataclass(frozen=True)
class CocoaFixture:
    path: Path
    plugin: Path
    libraries: Path
    record: dict[str, object]

    def write(self) -> Path:
        self.path.write_text(json.dumps(self.record), encoding="utf-8")
        return self.path


@pytest.fixture
def cocoa_fixture(tmp_path: Path) -> CocoaFixture:
    plugin = tmp_path / "plugin-build/plugins/platforms/libqcocoa.dylib"
    plugin.parent.mkdir(parents=True)
    plugin.write_bytes(b"Synthetic Cocoa plugin: never execute")
    libraries = tmp_path / "site-packages/PySide6/Qt/lib"
    hashes: dict[str, str] = {}
    for name in QT_LIBRARIES:
        path = libraries / f"{name}.framework/Versions/A/{name}"
        path.parent.mkdir(parents=True)
        path.write_bytes(f"Synthetic {name} provider".encode())
        hashes[name] = file_sha256(path)
    record: dict[str, object] = {
        "schema_version": 1,
        "patch_id": "qt-6.11.2-cocoa-borrowed-id",
        "source_revision": QTBASE_REVISION,
        "patch_sha256": "sha256:" + "1" * 64,
        "platform": "darwin",
        "architecture": "arm64",
        "pyside_version": "6.11.2",
        "qt_version": "6.11.2",
        "plugin": {
            "path": "plugin-build/plugins/platforms/libqcocoa.dylib",
            "sha256": file_sha256(plugin),
        },
        "qt_libraries": hashes,
    }
    fixture = CocoaFixture(tmp_path / "manifest.json", plugin, libraries, record)
    fixture.write()
    return fixture
