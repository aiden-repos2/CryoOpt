from pathlib import Path

import pytest
from tests.unit._matched_build_fixture import (
    add_file,
    collection,
    make_context,
    make_runtime,
    qt_info,
)
from tools.desktop.matched_build import prepare_matched_build
from tools.desktop.qt_collection import verify_qt_collection, verify_qt_discovery

from cryoopt.gui.qt_runtime_records import QtRuntimeError


@pytest.fixture(autouse=True)
def native_host(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tools.desktop.matched_build.sys.platform", "darwin")
    monkeypatch.setattr("tools.desktop.matched_build.platform.machine", lambda: "arm64")


def test_actual_discovery_fields_and_complete_collection_are_recorded(
    tmp_path: Path,
) -> None:
    context = make_context(tmp_path)
    discovery = verify_qt_discovery(context, qt_info(context))
    assert discovery["package_location"] == str(
        context.manifest.python_root / "PySide6"
    )
    binaries, datas, pure = collection(context)
    audit = verify_qt_collection(context, binaries + binaries[:1], datas, pure=pure)
    assert audit["manifest_path"] == str(context.manifest_path)
    assert audit["runtime_inventory_sha256"] == context.manifest.inventory.sha256
    entries = audit["entries"]
    assert isinstance(entries, list) and len(entries) == len(binaries + datas + pure)
    assert {item["typecode"] for item in entries} == {
        "BINARY",
        "EXTENSION",
        "DATA",
        "PYMODULE",
    }
    assert all(
        Path(item["source"]).is_relative_to(context.manifest.python_root)
        for item in entries
    )


@pytest.mark.parametrize(
    "field",
    (
        "package",
        "version",
        "library",
        "PluginsPath",
        "TranslationsPath",
        "DataPath",
        "QmlImportsPath",
    ),
)
def test_foreign_qt_discovery_is_rejected(tmp_path: Path, field: str) -> None:
    context = make_context(tmp_path)
    info = qt_info(context)
    if field == "package":
        info.package_location = tmp_path
    elif field == "library":
        info.qt_lib_dir = tmp_path
    elif field == "version":
        info.version = [6, 11, 1]
    else:
        info.location[field] = str(tmp_path)
    with pytest.raises(QtRuntimeError):
        verify_qt_discovery(context, info)


@pytest.mark.parametrize(
    "required",
    (
        "QtCore.abi3.so",
        "Shiboken.abi3.so",
        "QtDBus",
        "QtQml",
        "libqcocoa.dylib",
        "libqoffscreen.dylib",
        "QtWebEngineProcess",
        "qtwebengine_resources.pak",
        "icudtl.dat",
        "en-US.pak",
        "PrivacyInfo.xcprivacy",
        "METADATA",
        "LICENSE",
    ),
)
def test_required_native_resources_and_metadata_cannot_be_pruned(
    tmp_path: Path, required: str
) -> None:
    context = make_context(tmp_path)
    binaries, datas, pure = collection(context)
    binaries = [item for item in binaries if Path(item[1]).name != required]
    datas = [item for item in datas if Path(item[1]).name != required]
    with pytest.raises(QtRuntimeError, match="omitted"):
        verify_qt_collection(context, binaries, datas, pure=pure)


def test_foreign_binary_or_pure_module_cannot_win_collection(tmp_path: Path) -> None:
    context = make_context(tmp_path)
    binaries, datas, pure = collection(context)
    outside = tmp_path / "stock/PySide6/QtCore.abi3.so"
    outside.parent.mkdir(parents=True)
    outside.write_bytes(b"stock")
    for entry in (
        ("elsewhere/QtCore.abi3.so", str(outside), "EXTENSION"),
        ("PySide6.support", str(outside), "PYMODULE"),
    ):
        with pytest.raises(QtRuntimeError, match="outside"):
            verify_qt_collection(context, binaries, datas, pure=[*pure, entry])


def test_conflicting_destination_or_wrong_native_type_is_rejected(
    tmp_path: Path,
) -> None:
    context = make_context(tmp_path)
    binaries, datas, pure = collection(context)
    destination, source, kind = binaries[0]
    conflicting = (destination, binaries[1][1], kind)
    with pytest.raises(QtRuntimeError, match="Conflicting"):
        verify_qt_collection(context, [*binaries, conflicting], datas, pure=pure)
    wrong_type = (destination, source, "DATA")
    with pytest.raises(QtRuntimeError, match="destination/type"):
        verify_qt_collection(context, [wrong_type, *binaries[1:]], datas, pure=pure)


@pytest.mark.parametrize("target", ("../../outside", "/absolute", "missing", "alias"))
def test_bad_qt_collection_links_are_rejected(tmp_path: Path, target: str) -> None:
    context = make_context(tmp_path)
    binaries, datas, pure = collection(context)
    link = ("PySide6/alias", target, "SYMLINK")
    with pytest.raises(QtRuntimeError):
        verify_qt_collection(context, [*binaries, link], datas, pure=pure)


def test_confined_framework_alias_is_recorded(tmp_path: Path) -> None:
    context = make_context(tmp_path)
    binaries, datas, pure = collection(context)
    link = ("PySide6/Qt/lib/QtCore.framework/Versions/Current", "A", "SYMLINK")
    audit = verify_qt_collection(context, [*binaries, link], datas, pure=pure)
    assert {"destination": link[0], "typecode": "SYMLINK", "target": "A"} in audit[
        "entries"
    ]  # type: ignore[operator]


def test_regenerated_signatures_are_not_required_original_resource_inputs(
    tmp_path: Path,
) -> None:
    runtime = make_runtime(tmp_path / "selected")
    add_file(
        runtime,
        "python/PySide6/Qt/lib/QtWebEngineCore.framework/Versions/A/Helpers/"
        "QtWebEngineProcess.app/Contents/_CodeSignature/CodeResources",
        b"original signature",
    )
    runtime.write_inventory()
    runtime.write()
    context = prepare_matched_build(runtime.path, tmp_path / "build")
    binaries, datas, pure = collection(context)
    datas = [item for item in datas if "_CodeSignature" not in Path(item[1]).parts]
    verify_qt_collection(context, binaries, datas, pure=pure)


@pytest.mark.parametrize("current", ("A", "Current", "../../../../../../outside"))
def test_standard_framework_alias_chain_resolves_prefixes(
    tmp_path: Path, current: str
) -> None:
    context = make_context(tmp_path)
    binaries, datas, pure = collection(context)
    framework = "PySide6/Qt/lib/QtCore.framework"
    links = [
        (f"{framework}/QtCore", "Versions/Current/QtCore", "SYMLINK"),
        (f"{framework}/Resources", "Versions/Current/Resources", "SYMLINK"),
        (f"{framework}/Versions/Current", current, "SYMLINK"),
    ]
    if current != "A":
        with pytest.raises(QtRuntimeError, match=r"cycle|escapes"):
            verify_qt_collection(context, [*binaries, *links], datas, pure=pure)
        return
    audit = verify_qt_collection(context, [*binaries, *links], datas, pure=pure)
    entries = audit["entries"]
    assert isinstance(entries, list)
    assert [item for item in entries if item["typecode"] == "SYMLINK"] == [
        {"destination": name, "typecode": kind, "target": target}
        for name, target, kind in sorted(links)
    ]
