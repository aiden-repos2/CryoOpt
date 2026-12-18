"""Native notices use recorded source paths and preserve exact shipped identities."""

import hashlib
import json
import os
from pathlib import Path
from typing import cast

import pytest
from tools.desktop import debian_notices, native_notices
from tools.desktop.debian_notices import DebianPackage, Ownership

# Windows disk paths cannot include Debian multiarch colons.
PACKAGE = "libdemo" if os.name == "nt" else "libdemo:arm64"


def _hash(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _toc(path: Path, entries: list[tuple[str, str, str]]) -> Path:
    record: list[object] = [None] * 20
    record[15] = entries
    path.write_text(repr(tuple(record)))
    return path


@pytest.fixture
def inputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, Path]:
    bundle = tmp_path / "CryoOpt"
    (bundle / "_internal").mkdir(parents=True)
    (bundle / "_internal/libdemo.so").write_bytes(b"transformed bundled bytes")
    source = tmp_path / "libdemo-source.so"
    source.write_bytes(b"original source bytes")
    toc = _toc(tmp_path / "Analysis-00.toc", [("libdemo.so", str(source), "BINARY")])
    docs = tmp_path / "doc"
    (docs / "libdemo").mkdir(parents=True)
    (docs / "libdemo/copyright").write_bytes(b"Exact copyright\n")
    monkeypatch.setattr(debian_notices, "DOC_ROOT", docs)
    monkeypatch.setattr(debian_notices, "COMMON_ROOT", tmp_path / "common")
    monkeypatch.setattr(
        native_notices,
        "package_owner",
        lambda source: Ownership("matched", DebianPackage(PACKAGE, "1.2", "arm64")),
    )
    return bundle, toc, source


def test_exact_copy_source_and_transformed_bundle_hashes(
    inputs: tuple[Path, Path, Path], tmp_path: Path
) -> None:
    bundle, toc, source = inputs
    output = tmp_path / "notices"
    inventory = native_notices.collect_native_notices(bundle, toc, output)
    entries = cast(list[dict[str, object]], inventory["binaries"])
    assert len(entries) == 1
    assert entries[0]["source_path"] == str(source)
    assert entries[0]["source_sha256"] == _hash(b"original source bytes")
    assert entries[0]["bundle_sha256"] == _hash(b"transformed bundled bytes")
    assert entries[0]["source_sha256"] != entries[0]["bundle_sha256"]
    assert (
        output / "packages" / PACKAGE / "copyright"
    ).read_bytes() == b"Exact copyright\n"
    assert json.loads((output / "inventory.json").read_text()) == inventory
    assert inventory["analysis_toc_sha256"] == _hash(toc.read_bytes())
    assert source.read_bytes() == b"original source bytes"
    assert (
        bundle / "_internal/libdemo.so"
    ).read_bytes() == b"transformed bundled bytes"
    assert inventory["status"] == "partial"


def test_package_deduplication_and_extension_scope(
    inputs: tuple[Path, Path, Path], tmp_path: Path
) -> None:
    bundle, toc, source = inputs
    (bundle / "_internal/second.so").write_bytes(b"second library")
    _toc(
        toc,
        [
            ("libdemo.so", str(source), "BINARY"),
            ("second.so", str(source), "BINARY"),
            ("extension.so", str(source), "EXTENSION"),
        ],
    )
    inventory = native_notices.collect_native_notices(bundle, toc, tmp_path / "notices")
    assert len(cast(list[object], inventory["binaries"])) == 2
    assert list(cast(dict[str, object], inventory["packages"])) == [PACKAGE]


@pytest.mark.parametrize("status", ("unmatched", "ambiguous", "lookup_unavailable"))
def test_unknown_wheel_or_ambiguous_ownership_is_explicit(
    inputs: tuple[Path, Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    status: str,
) -> None:
    bundle, toc, _ = inputs
    monkeypatch.setattr(
        native_notices, "package_owner", lambda source: Ownership(status)
    )
    inventory = native_notices.collect_native_notices(bundle, toc, tmp_path / "notices")
    assert cast(list[dict[str, object]], inventory["binaries"])[0]["status"] == status
    assert inventory["packages"] == {}


@pytest.mark.parametrize("missing", ("source", "bundle"))
def test_missing_binary_paths_are_explicit(
    inputs: tuple[Path, Path, Path],
    tmp_path: Path,
    missing: str,
) -> None:
    bundle, toc, source = inputs
    (source if missing == "source" else bundle / "_internal/libdemo.so").unlink()
    inventory = native_notices.collect_native_notices(bundle, toc, tmp_path / "notices")
    assert (
        cast(list[dict[str, object]], inventory["binaries"])[0]["status"]
        == f"missing_{missing}"
    )
    assert inventory["packages"] == {}


@pytest.mark.parametrize(
    "relative", ("../outside.so", "/absolute.so", "a\\b", ".", "a//b", "a/./b")
)
def test_unsafe_binary_destinations_fail_before_writing(
    inputs: tuple[Path, Path, Path],
    tmp_path: Path,
    relative: str,
) -> None:
    bundle, toc, source = inputs
    _toc(toc, [(relative, str(source), "BINARY")])
    output = tmp_path / "notices"
    with pytest.raises(ValueError, match="remain relative"):
        native_notices.collect_native_notices(bundle, toc, output)
    assert not output.exists()


def test_bundle_link_escape_is_rejected(
    inputs: tuple[Path, Path, Path], tmp_path: Path
) -> None:
    bundle, toc, source = inputs
    target = bundle / "_internal/libdemo.so"
    target.unlink()
    target.symlink_to(source)
    with pytest.raises(ValueError, match="escapes the bundle"):
        native_notices.collect_native_notices(bundle, toc, tmp_path / "notices")


def test_safe_in_bundle_link_retains_declared_mapping(
    inputs: tuple[Path, Path, Path], tmp_path: Path
) -> None:
    bundle, toc, _ = inputs
    target = bundle / "_internal/libdemo.so"
    target.rename(target.with_name("libdemo.so.1"))
    target.symlink_to("libdemo.so.1")
    inventory = native_notices.collect_native_notices(bundle, toc, tmp_path / "notices")
    assert (
        cast(list[dict[str, object]], inventory["binaries"])[0]["bundle_path"]
        == "_internal/libdemo.so"
    )


def test_existing_destination_is_preserved(
    inputs: tuple[Path, Path, Path], tmp_path: Path
) -> None:
    bundle, toc, _ = inputs
    output = tmp_path / "notices"
    output.mkdir()
    (output / "sentinel").write_bytes(b"preserve")
    with pytest.raises(FileExistsError):
        native_notices.collect_native_notices(bundle, toc, output)
    assert list(output.iterdir()) == [output / "sentinel"]
    assert (output / "sentinel").read_bytes() == b"preserve"


def test_source_change_during_lookup_is_rejected(
    inputs: tuple[Path, Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle, toc, source = inputs

    def changed(path: Path) -> Ownership:
        path.write_bytes(b"changed")
        return Ownership("unmatched")

    monkeypatch.setattr(native_notices, "package_owner", changed)
    with pytest.raises(RuntimeError, match="Binary changed"):
        native_notices.collect_native_notices(bundle, toc, tmp_path / "notices")
    assert source.read_bytes() == b"changed"


def test_analysis_change_during_lookup_is_rejected(
    inputs: tuple[Path, Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle, toc, _ = inputs

    def changed(path: Path) -> Ownership:
        toc.write_text("changed")
        return Ownership("unmatched")

    monkeypatch.setattr(native_notices, "package_owner", changed)
    with pytest.raises(RuntimeError, match="analysis changed"):
        native_notices.collect_native_notices(bundle, toc, tmp_path / "notices")


def test_unknown_analysis_shape_is_rejected(
    inputs: tuple[Path, Path, Path], tmp_path: Path
) -> None:
    bundle, toc, _ = inputs
    toc.write_text("([],)")
    with pytest.raises(ValueError, match="Unsupported PyInstaller"):
        native_notices.collect_native_notices(bundle, toc, tmp_path / "notices")
