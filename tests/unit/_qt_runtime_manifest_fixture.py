import hashlib
import json
from pathlib import Path
from typing import cast

import pytest

from cryoopt.gui.cocoa_manifest import QTBASE_REVISION
from cryoopt.gui.qt_runtime_manifest import PATCH_NAMES
from cryoopt.gui.qt_runtime_records import FROZEN_MANIFEST_RELATIVE


def digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


class RuntimeFixture:
    def __init__(self, root: Path, layout: str = "source") -> None:
        self.root = root
        self.path = root / (
            FROZEN_MANIFEST_RELATIVE if layout == "frozen" else "qt-runtime.json"
        )
        self.inventory_path = self.path.with_name("qt-runtime-files.json")
        self.files: dict[str, dict[str, object]] = {}
        self.record: dict[str, object] = {
            "schema_version": 1,
            "layout": layout,
            "platform": "darwin",
            "architecture": "arm64",
            "qt_version": "6.11.2",
            "pyside_version": "6.11.2",
            "source_revision": QTBASE_REVISION,
            "patches": [
                {"name": name, "sha256": digest(name.encode())} for name in PATCH_NAMES
            ],
            "python_root": "python" if layout == "source" else "Frameworks",
        }
        python = self.record["python_root"]
        direct = (
            "QtCore",
            "QtGui",
            "QtWidgets",
            "QtWebEngineCore",
            "QtWebEngineWidgets",
        )
        groups = {
            "frameworks": {
                name: f"{python}/PySide6/Qt/lib/{name}.framework/Versions/A/{name}"
                for name in (*direct, "QtDBus", "QtQml")
            },
            "bindings": {
                **{
                    f"PySide6.{name}": f"{python}/PySide6/{name}.abi3.so"
                    for name in direct
                },
                "shiboken6.Shiboken": f"{python}/shiboken6/Shiboken.abi3.so",
            },
            "plugins": {
                name: f"{python}/PySide6/Qt/plugins/platforms/libq{name}.dylib"
                for name in ("cocoa", "offscreen")
            },
        }
        for group, providers in groups.items():
            entries = {}
            for name, relative in providers.items():
                data = name.encode()
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                self.files[relative] = {"sha256": digest(data), "bytes": len(data)}
                entries[name] = {"path": relative, "sha256": digest(data)}
            self.record[group] = entries
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.write_inventory()
        self.write()

    def providers(self, group: str) -> dict[str, dict[str, object]]:
        return cast(dict[str, dict[str, object]], self.record[group])

    def write_inventory(self, data: bytes | None = None) -> None:
        if data is None:
            data = json.dumps(
                {
                    "files": self.files,
                    "bytes": sum(
                        cast(int, item.get("bytes", 0)) for item in self.files.values()
                    ),
                }
            ).encode()
        self.inventory_path.write_bytes(data)
        self.record["inventory"] = {
            "path": self.inventory_path.relative_to(self.root).as_posix(),
            "sha256": digest(data),
        }

    def write(self) -> Path:
        self.path.write_text(json.dumps(self.record), encoding="utf-8")
        return self.path


@pytest.fixture
def runtime_fixture(tmp_path: Path) -> RuntimeFixture:
    return RuntimeFixture(tmp_path / "private runtime")
