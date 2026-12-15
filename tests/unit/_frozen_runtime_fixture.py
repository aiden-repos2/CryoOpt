import json
import os
from dataclasses import dataclass
from pathlib import Path

import pytest
from tests.unit._qt_runtime_manifest_fixture import RuntimeFixture, digest
from tools.desktop import matched_build
from tools.desktop.build_inventory import write_json
from tools.desktop.frozen_runtime_audit import audit_bundle_collection
from tools.desktop.matched_build import MatchedBuildInput

from cryoopt.gui.qt_runtime_manifest import load_runtime_manifest


@dataclass
class FrozenFixture:
    source: RuntimeFixture
    context: MatchedBuildInput
    bundle: Path
    toc: list[tuple[str, str, str]]

    @property
    def root(self) -> Path:
        return self.bundle / "Contents"

    @property
    def records(self) -> Path:
        return self.root / "Resources"

    def link(self, relative: str, target: str) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(target)
        self.toc.append((f"Contents/{relative}", target, "SYMLINK"))
        return path

    def publish_audit(self) -> None:
        path = self.source.root.parent / "qt-bundle-collection.json"
        path.write_text(json.dumps(audit_bundle_collection(self.context, self.toc)))


@pytest.fixture
def frozen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FrozenFixture:
    # The native files are stand-ins. Exercise the audit on every CI host.
    monkeypatch.setattr(matched_build, "_require_native_host", lambda: None)
    root = tmp_path
    source = RuntimeFixture(root / "build/runtime")
    added = {
        "PySide6/assets/data.txt": b"unchanged asset",
        "PySide6/__init__.py": b"package in PYZ",
        "PySide6/libpyside6.abi3.6.11.dylib": b"pyside support",
        "PySide6/libpyside6qml.abi3.6.11.dylib": b"pyside qml support",
        "shiboken6/libshiboken6.abi3.6.11.dylib": b"shiboken support",
        "PySide6/Qt/lib/QtCore.framework/Versions/A/Resources/Info.plist": b"plist",
        "PySide6/Qt/lib/QtWebEngineCore.framework/Versions/A/Helpers/"
        "QtWebEngineProcess.app/Contents/MacOS/QtWebEngineProcess": b"helper",
    }
    for name in ("pyside6", "pyside6_addons", "pyside6_essentials", "shiboken6"):
        added[f"{name}-6.11.2.dist-info/METADATA"] = f"Name: {name}".encode()
    for relative, data in added.items():
        name = f"python/{relative}"
        path = source.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        source.files[name] = {"sha256": digest(data), "bytes": len(data)}
    source.write_inventory()
    source.write()
    context = MatchedBuildInput(
        source.path,
        digest(source.path.read_bytes()),
        source.path,
        load_runtime_manifest(source.path),
    )
    bundle = root / "CryoOpt.app"
    contents = bundle / "Contents"
    (contents / "Frameworks").mkdir(parents=True)
    (contents / "Resources").mkdir()
    entries: list[dict[str, object]] = []
    toc: list[tuple[str, str, str]] = []
    for name, value in source.files.items():
        path = source.root / name
        relative = name.removeprefix("python/")
        native = (
            path.suffix in {".so", ".dylib"}
            or path.name == "QtWebEngineProcess"
            or (path.parent.name == "A" and path.name.startswith("Qt"))
        )
        kind = "EXTENSION" if path.suffix == ".so" else "BINARY" if native else "DATA"
        if path.suffix == ".py":
            kind = "PYMODULE"
        entries.append(
            {
                "destination": "PySide6" if kind == "PYMODULE" else relative,
                "source": str(path),
                "typecode": kind,
                "sha256": value["sha256"],
            }
        )
        if kind == "PYMODULE":
            continue
        base = "Frameworks" if native or ".framework/" in relative else "Resources"
        destination = contents / base / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        data = path.read_bytes()
        destination.write_bytes(b"transformed:" + data if native else data)
        toc.append((f"Contents/{base}/{relative}", str(path), kind))
    fixture = FrozenFixture(source, context, bundle, toc)
    for name in ("pyside6", "pyside6_addons", "pyside6_essentials", "shiboken6"):
        directory = f"{name}-6.11.2.dist-info"
        fixture.link(f"Frameworks/{directory}", f"../Resources/{directory}")
    fixture.link("Frameworks/PySide6/assets", "../../Resources/PySide6/assets")
    framework = "Frameworks/PySide6/Qt/lib/QtCore.framework"
    fixture.link(f"{framework}/Versions/Current", "A")
    fixture.link(f"{framework}/QtCore", "Versions/Current/QtCore")
    for name in ("PySide6/QtCore.abi3.so", "shiboken6/Shiboken.abi3.so"):
        alias = contents / "Resources" / name
        target = os.path.relpath(contents / "Frameworks" / name, alias.parent)
        fixture.link(f"Resources/{name}", target)
    aliases = {
        name: path.path.relative_to(context.manifest.python_root).as_posix()
        for name, path in context.manifest.frameworks
    }
    aliases["QtCore"] = "PySide6/Qt/lib/QtCore.framework/QtCore"
    for name, package in (
        ("libpyside6.abi3.6.11.dylib", "PySide6"),
        ("libpyside6qml.abi3.6.11.dylib", "PySide6"),
        ("libshiboken6.abi3.6.11.dylib", "shiboken6"),
    ):
        aliases[name] = f"{package}/{name}"
    for name, target in aliases.items():
        entries.append({"destination": name, "target": target, "typecode": "SYMLINK"})
        fixture.link(f"Frameworks/{name}", target)
        fixture.link(f"Resources/{name}", f"../Frameworks/{name}")
    write_json(
        source.root.parent / "qt-collection.json",
        {
            "schema_version": 1,
            "manifest_path": str(source.path),
            "manifest_sha256": digest(source.path.read_bytes()),
            "runtime_inventory_sha256": context.manifest.inventory.sha256,
            "entries": entries,
        },
    )
    fixture.publish_audit()
    return fixture
