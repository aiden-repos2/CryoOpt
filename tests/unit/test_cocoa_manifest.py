"""The explicit overlay record cannot widen the native plugin search boundary."""

from dataclasses import FrozenInstanceError
from pathlib import Path
from typing import cast

import pytest
from tests.unit._cocoa_fixture import CocoaFixture
from tests.unit._cocoa_fixture import cocoa_fixture as cocoa_fixture

from cryoopt.gui.cocoa_manifest import (
    QTBASE_REVISION,
    CocoaOverrideError,
    file_sha256,
    load_cocoa_manifest,
    verify_provider_hashes,
)


def test_exact_manifest_and_raw_provider_bytes(cocoa_fixture: CocoaFixture) -> None:
    manifest = load_cocoa_manifest(cocoa_fixture.path)
    assert manifest.source_revision == QTBASE_REVISION
    assert manifest.patch_id == "qt-6.11.2-cocoa-borrowed-id"
    assert manifest.plugin_path == cocoa_fixture.plugin.resolve()
    assert manifest.plugin_root == cocoa_fixture.plugin.parent.parent.resolve()
    verify_provider_hashes(manifest, cocoa_fixture.libraries)
    with pytest.raises(FrozenInstanceError):
        manifest.patch_id = "changed"  # type: ignore[misc]


@pytest.mark.parametrize(
    ("key", "value"),
    (
        ("schema_version", True),
        ("schema_version", 1.0),
        ("schema_version", 2),
        ("platform", "linux"),
        ("architecture", "x86_64"),
        ("pyside_version", "6.11.1"),
        ("qt_version", "6.11.3"),
        ("source_revision", "0" * 40),
        ("patch_id", "../../repair"),
        ("patch_id", "é"),
        ("patch_id", "x" * 97),
        ("patch_sha256", "sha256:" + "A" * 64),
        ("plugin", []),
        ("qt_libraries", {"QtCore": "sha256:" + "0" * 64}),
        ("unknown", "value"),
    ),
)
def test_invalid_metadata_is_rejected(
    cocoa_fixture: CocoaFixture, key: str, value: object
) -> None:
    cocoa_fixture.record[key] = value
    with pytest.raises(CocoaOverrideError):
        load_cocoa_manifest(cocoa_fixture.write())


@pytest.mark.parametrize(
    "data",
    (
        b'{"schema_version":1,"schema_version":1}',
        b'{"plugin":{"path":"x","path":"x"}}',
        b"\xff",
        b"[" * 2000 + b"]" * 2000,
        b" " * (16 * 1024 + 1),
        b"[]",
        b"null",
        b"{",
        b"{}",
    ),
)
def test_malformed_oversized_or_duplicate_json_is_rejected(
    cocoa_fixture: CocoaFixture, data: bytes
) -> None:
    cocoa_fixture.path.write_bytes(data)
    with pytest.raises(CocoaOverrideError):
        load_cocoa_manifest(cocoa_fixture.path)


@pytest.mark.parametrize(
    "path",
    (
        "../plugins/platforms/libqcocoa.dylib",
        "/plugins/platforms/libqcocoa.dylib",
        "plugin-build//plugins/platforms/libqcocoa.dylib",
        "plugin-build/./plugins/platforms/libqcocoa.dylib",
        "plugin-build/plugins/platforms/other.dylib",
        "plugin-build\\plugins/platforms/libqcocoa.dylib",
        "bad\x00/plugins/platforms/libqcocoa.dylib",
        "",
        "x" * 1025,
    ),
)
def test_plugin_path_is_relative_canonical_and_confined(
    cocoa_fixture: CocoaFixture, path: str
) -> None:
    cast(dict[str, object], cocoa_fixture.record["plugin"])["path"] = path
    with pytest.raises(CocoaOverrideError):
        load_cocoa_manifest(cocoa_fixture.write())


def test_symlink_escape_is_rejected(
    cocoa_fixture: CocoaFixture, tmp_path: Path
) -> None:
    outside = tmp_path / "outside/platforms/libqcocoa.dylib"
    outside.parent.mkdir(parents=True)
    outside.write_bytes(cocoa_fixture.plugin.read_bytes())
    manifest_directory = tmp_path / "selected"
    manifest_directory.mkdir()
    (manifest_directory / "plugin-build").symlink_to(
        tmp_path / "outside", target_is_directory=True
    )
    cocoa_fixture.record["plugin"] = {
        "path": "plugin-build/platforms/libqcocoa.dylib",
        "sha256": file_sha256(outside),
    }
    cocoa_fixture.write()
    selected_manifest = manifest_directory / "manifest.json"
    selected_manifest.write_bytes(cocoa_fixture.path.read_bytes())
    with pytest.raises(CocoaOverrideError, match="confined"):
        load_cocoa_manifest(selected_manifest)


@pytest.mark.parametrize("extra", ("imageformats/extra", "platforms/extra"))
def test_only_cocoa_may_be_enabled_by_the_plugin_root(
    cocoa_fixture: CocoaFixture, extra: str
) -> None:
    path = cocoa_fixture.plugin.parent.parent / extra
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(b"unverified")
    with pytest.raises(CocoaOverrideError, match="only the confined"):
        load_cocoa_manifest(cocoa_fixture.path)


def test_missing_or_changed_plugin_rejected(cocoa_fixture: CocoaFixture) -> None:
    cocoa_fixture.plugin.write_bytes(b"replacement")
    with pytest.raises(CocoaOverrideError, match="SHA-256 mismatch"):
        load_cocoa_manifest(cocoa_fixture.path)
    cocoa_fixture.plugin.unlink()
    with pytest.raises(CocoaOverrideError, match="Cannot read"):
        load_cocoa_manifest(cocoa_fixture.path)


@pytest.mark.parametrize("name", ("QtCore", "QtGui", "QtWidgets"))
def test_each_raw_qt_provider_is_required(
    cocoa_fixture: CocoaFixture, name: str
) -> None:
    manifest = load_cocoa_manifest(cocoa_fixture.path)
    path = cocoa_fixture.libraries / f"{name}.framework/Versions/A/{name}"
    path.write_bytes(b"different provider")
    with pytest.raises(CocoaOverrideError, match=f"{name} provider SHA-256 mismatch"):
        verify_provider_hashes(manifest, cocoa_fixture.libraries)
    path.unlink()
    with pytest.raises(CocoaOverrideError, match="Missing"):
        verify_provider_hashes(manifest, cocoa_fixture.libraries)


def test_provider_size_is_bounded(
    cocoa_fixture: CocoaFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("cryoopt.gui.cocoa_manifest._BINARY_LIMIT", 4)
    with pytest.raises(CocoaOverrideError, match="oversized"):
        file_sha256(cocoa_fixture.plugin)
