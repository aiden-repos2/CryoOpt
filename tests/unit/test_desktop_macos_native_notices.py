"""macOS notice collection keeps original and shipped library identities distinct."""

import hashlib
import json
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from unittest.mock import Mock

import pytest
from tools.desktop import macos_native_notices as notices
from tools.desktop.conda_notices import CondaPackage, Ownership


def _hash(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _toc(path: Path, entries: list[tuple[str, str, str]]) -> None:
    record: list[object] = [None] * 20
    record[15] = entries
    path.write_text(repr(tuple(record)))


@dataclass
class Inputs:
    bundle: Path
    prefix: Path
    source: Path
    target: Path
    toc: Path
    output: Path
    package: CondaPackage
    index: Mock
    constructor: Mock
    copier: Mock

    def collect(self) -> dict[str, object]:
        return notices.collect_macos_native_notices(
            self.bundle, self.toc, self.output, prefix=self.prefix
        )


@pytest.fixture
def inputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Inputs:
    bundle = tmp_path / "CryoOpt.app"
    target = bundle / "Contents/Frameworks/libdemo.dylib"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"relocated and signed library")
    prefix = tmp_path / "interpreter"
    source = prefix / "lib/libdemo.dylib"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"original library")
    toc = tmp_path / "Analysis-00.toc"
    _toc(toc, [(target.name, str(source), "BINARY")])
    package = CondaPackage(
        "libdemo", "1.2", "build_0", "osx-arm64", "BSD-3-Clause", "record", "hash", None
    )
    index = Mock()
    index.owner.return_value = Ownership("matched", package)
    constructor = Mock(return_value=index)

    def copy(candidate: CondaPackage, destination: Path) -> dict[str, object]:
        destination.mkdir(parents=True)
        (destination / "LICENSE").write_bytes(b"exact cached notice")
        return {"status": "copied", "declared_license": candidate.declared_license}

    copier = Mock(side_effect=copy)
    monkeypatch.setattr(notices, "CondaIndex", constructor)
    monkeypatch.setattr(notices, "copy_package_notices", copier)
    return Inputs(
        bundle,
        prefix,
        source,
        target,
        toc,
        tmp_path / "notices",
        package,
        index,
        constructor,
        copier,
    )


def test_actual_original_and_transformed_shipped_hashes(inputs: Inputs) -> None:
    inventory = inputs.collect()
    saved = json.loads((inputs.output / "inventory.json").read_text())
    entry = saved["binaries"][0]
    assert entry["source_path"] == str(inputs.source)
    assert entry["resolved_source_path"] == str(inputs.source.resolve())
    assert entry["bundle_path"] == "Contents/Frameworks/libdemo.dylib"
    assert entry["source_sha256"] == _hash(inputs.source)
    assert entry["bundle_sha256"] == _hash(inputs.target)
    assert entry["source_sha256"] != entry["bundle_sha256"]
    assert saved["analysis_toc_sha256"] == _hash(inputs.toc)
    assert saved["interpreter_prefix"] == str(inputs.prefix)
    assert saved["status"] == inventory["status"] == "partial"
    directory = inputs.output / "packages" / inputs.package.identity
    assert (directory / "LICENSE").read_bytes() == b"exact cached notice"
    inputs.constructor.assert_called_once_with(inputs.prefix)
    inputs.index.owner.assert_called_once_with(inputs.source)
    inputs.copier.assert_called_once_with(inputs.package, directory)
    assert inputs.source.read_bytes() == b"original library"
    assert inputs.target.read_bytes() == b"relocated and signed library"


def test_external_providers_and_extensions_are_excluded_and_packages_deduplicated(
    inputs: Inputs, tmp_path: Path
) -> None:
    second = inputs.target.with_name("second.dylib")
    second.write_bytes(b"second transformed library")
    _toc(
        inputs.toc,
        [
            (inputs.target.name, str(inputs.source), "BINARY"),
            (second.name, str(inputs.source), "BINARY"),
            ("PySide6/Qt/lib/QtCore", str(tmp_path / "wheel/QtCore"), "BINARY"),
            ("extension.so", str(inputs.source), "EXTENSION"),
        ],
    )
    inventory = inputs.collect()
    assert inventory["excluded_binary_count"] == 1
    saved = json.loads((inputs.output / "inventory.json").read_text())
    assert len(saved["binaries"]) == 2
    assert list(saved["packages"]) == [inputs.package.identity]
    assert inputs.index.owner.call_count == 2
    inputs.copier.assert_called_once()


@pytest.mark.parametrize("status", ["unmatched", "ambiguous", "lookup_unavailable"])
def test_unresolved_ownership_is_explicit(inputs: Inputs, status: str) -> None:
    inputs.index.owner.return_value = Ownership(status)
    inputs.collect()
    saved = json.loads((inputs.output / "inventory.json").read_text())
    assert saved["binaries"][0]["status"] == status
    assert saved["packages"] == {}
    inputs.copier.assert_not_called()


def test_ambiguous_ownership_keeps_each_candidates_notice(inputs: Inputs) -> None:
    candidates = tuple(
        replace(inputs.package, name=name, declared_license=license_name)
        for name, license_name in (
            ("libzlib", "Zlib"),
            ("zlib", "Zlib AND BSD-3-Clause"),
        )
    )
    identities = [candidate.identity for candidate in candidates]
    inputs.index.owner.return_value = Ownership(
        "ambiguous", candidates=tuple(identities), candidate_packages=candidates
    )

    def copy(candidate: CondaPackage, destination: Path) -> dict[str, object]:
        destination.mkdir(parents=True)
        (destination / "LICENSE").write_text(f"Notice for {candidate.identity}\n")
        return {"status": "copied", "declared_license": candidate.declared_license}

    inputs.copier.side_effect = copy
    inputs.collect()
    saved = json.loads((inputs.output / "inventory.json").read_text())
    entry = saved["binaries"][0]
    assert entry["status"] == "ambiguous" and "package" not in entry
    assert entry["ownership"]["package"] is None
    assert entry["ownership"]["candidates"] == identities
    assert entry["notice_packages"] == identities
    assert set(saved["packages"]) == set(identities)
    assert inputs.copier.call_count == 2
    for candidate in candidates:
        relative = Path("packages") / candidate.identity
        directory = inputs.output / relative
        assert (
            directory / "LICENSE"
        ).read_text() == f"Notice for {candidate.identity}\n"
        record = saved["packages"][candidate.identity]
        assert record["directory"] == relative.as_posix()
        assert record["declared_license"] == candidate.declared_license
        inputs.copier.assert_any_call(candidate, directory)


@pytest.mark.parametrize("missing", ["source", "bundle"])
def test_missing_binary_is_reported_without_lookup(
    inputs: Inputs, missing: str
) -> None:
    (inputs.source if missing == "source" else inputs.target).unlink()
    inputs.collect()
    saved = json.loads((inputs.output / "inventory.json").read_text())
    entry = saved["binaries"][0]
    assert entry["status"] == f"missing_{missing}"
    assert f"{missing}_sha256" not in entry
    assert saved["packages"] == {}
    inputs.index.owner.assert_not_called()
    inputs.copier.assert_not_called()


@pytest.mark.parametrize("relative", ["lib/libdemo.dylib", "QtDemo.framework/QtDemo"])
def test_selected_nested_destination_is_rejected_before_writing(
    inputs: Inputs, relative: str
) -> None:
    _toc(inputs.toc, [(relative, str(inputs.source), "BINARY")])
    with pytest.raises(ValueError, match="Unsupported interpreter-library"):
        inputs.collect()
    assert not inputs.output.exists()
    inputs.index.owner.assert_not_called()


def test_bundled_library_link_cannot_escape_frameworks(inputs: Inputs) -> None:
    inputs.target.unlink()
    inputs.target.symlink_to(inputs.source)
    with pytest.raises(ValueError, match="escapes Frameworks"):
        inputs.collect()
    assert not inputs.output.exists()


def test_safe_bundle_alias_retains_declared_destination(inputs: Inputs) -> None:
    resolved = inputs.target.with_name("libdemo.1.dylib")
    inputs.target.rename(resolved)
    inputs.target.symlink_to(resolved.name)
    inputs.collect()
    entry = json.loads((inputs.output / "inventory.json").read_text())["binaries"][0]
    assert entry["bundle_path"] == "Contents/Frameworks/libdemo.dylib"
    assert entry["bundle_sha256"] == _hash(resolved)


@pytest.mark.parametrize(
    "layout", ["non-app", "missing-frameworks", "linked-frameworks"]
)
def test_unsupported_bundle_is_rejected_before_writing(
    inputs: Inputs, tmp_path: Path, layout: str
) -> None:
    if layout == "non-app":
        renamed = inputs.bundle.with_suffix("")
        inputs.bundle.rename(renamed)
        inputs.bundle = renamed
    else:
        directory = inputs.target.parent
        directory.rename(tmp_path / "real-frameworks")
        if layout == "linked-frameworks":
            directory.symlink_to(tmp_path / "real-frameworks", target_is_directory=True)
    with pytest.raises(ValueError, match=r"bundle|real directory"):
        inputs.collect()
    assert not inputs.output.exists()
    inputs.constructor.assert_not_called()


@pytest.mark.parametrize("kind", ["directory", "dangling-link"])
def test_existing_destination_is_preserved(inputs: Inputs, kind: str) -> None:
    if kind == "directory":
        inputs.output.mkdir()
        (inputs.output / "sentinel").write_bytes(b"preserve")
    else:
        inputs.output.symlink_to("missing-notices", target_is_directory=True)
    with pytest.raises(FileExistsError, match="destination exists"):
        inputs.collect()
    if kind == "directory":
        assert list(inputs.output.iterdir()) == [inputs.output / "sentinel"]
        assert (inputs.output / "sentinel").read_bytes() == b"preserve"
    else:
        assert inputs.output.readlink() == Path("missing-notices")
    inputs.constructor.assert_not_called()


@pytest.mark.parametrize("changed", ["source", "bundle", "analysis"])
def test_input_drift_during_copy_is_rejected(inputs: Inputs, changed: str) -> None:
    path = {"source": inputs.source, "bundle": inputs.target, "analysis": inputs.toc}[
        changed
    ]

    def copy(_: CondaPackage, destination: Path) -> dict[str, object]:
        destination.mkdir(parents=True)
        (destination / "partial").write_bytes(b"preserve diagnostic output")
        path.write_bytes(b"changed during collection")
        return {"status": "copied"}

    inputs.copier.side_effect = copy
    expected = "Analysis changed" if changed == "analysis" else "library changed"
    with pytest.raises(RuntimeError, match=expected):
        inputs.collect()
    assert not (inputs.output / "inventory.json").exists()
    assert (
        inputs.output / "packages" / inputs.package.identity / "partial"
    ).read_bytes() == b"preserve diagnostic output"


def test_default_prefix_uses_selected_interpreter(
    inputs: Inputs, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "base_prefix", str(inputs.prefix))
    notices.collect_macos_native_notices(inputs.bundle, inputs.toc, inputs.output)
    inputs.constructor.assert_called_once_with(inputs.prefix)


def test_standard_framework_python_keeps_its_versioned_path(inputs: Inputs) -> None:
    relative = "Python.framework/Versions/3.12/Python"
    python = inputs.target.parent / relative
    python.parent.mkdir(parents=True)
    python.write_bytes(b"packaged Python")
    _toc(inputs.toc, [(relative, str(inputs.source), "BINARY")])
    inputs.collect()
    record = json.loads((inputs.output / "inventory.json").read_text())
    assert record["binaries"][0]["bundle_path"] == "Contents/Frameworks/" + relative
    assert record["binaries"][0]["bundle_sha256"] == _hash(python)
