"""Small inert source and selected-runtime records; no Qt is imported."""

import json
from pathlib import Path

from tools.desktop.build_inventory import file_hash
from tools.desktop.matched_build import MatchedBuildInput

from cryoopt.gui.qt_runtime_manifest import RuntimeFile, RuntimeManifest


def source_tree(root: Path) -> Path:
    root.mkdir()
    (root / ".cmake.conf").write_text('set(QT_REPO_MODULE_VERSION "6.11.2")\n')
    (root / "LICENSES").mkdir()
    (root / "LICENSES/MIT.txt").write_bytes(b"Notice exact bytes\r\n")
    (root / "qt_attribution.json").write_text(
        json.dumps(
            {"Id": "alpha", "Name": "Alpha", "License": "MIT", "LicenseId": "MIT"}
        )
    )
    return root


def selected_runtime(output: Path) -> MatchedBuildInput:
    root = output / "runtime"
    root.mkdir(parents=True)
    original = output / "original.json"
    manifest = root / "qt-runtime.json"
    inventory = root / "qt-runtime-files.json"
    original.write_bytes(b'{"already_validated_fixture": true}\n')
    manifest.write_bytes(original.read_bytes())
    inventory.write_bytes(b'{"files": {}}\n')
    return MatchedBuildInput(
        original,
        file_hash(original),
        manifest,
        RuntimeManifest(
            root,
            "source",
            root / "python",
            RuntimeFile(inventory, file_hash(inventory)),
            (),
            (),
            (),
            (),
        ),
    )


def bundle_tree(root: Path) -> Path:
    parent = root / "Contents/Resources/cryoopt-notices"
    parent.mkdir(parents=True)
    (parent / "existing.txt").write_bytes(b"keep")
    return root
