"""Installed Conda records identify exact native paths without a package manager."""

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import pytest
from tools.desktop import conda_notices
from tools.desktop.conda_notices import CondaIndex, CondaPackage


@dataclass
class Installed:
    prefix: Path
    cache: Path
    path: Path
    source: Path
    record: dict[str, object]

    def write(self) -> None:
        self.path.write_text(json.dumps(self.record))

    def package(self) -> CondaPackage:
        owner = CondaIndex(self.prefix).owner(self.source)
        assert owner.status == "matched" and owner.package is not None
        return owner.package


@pytest.fixture
def installed(tmp_path: Path) -> Installed:
    prefix = tmp_path / "prefix"
    cache = tmp_path / "cache/demo-1.2-h123_0"
    (prefix / "conda-meta").mkdir(parents=True)
    (prefix / "lib").mkdir()
    (cache / "info/licenses").mkdir(parents=True)
    (cache / "info/recipe").mkdir()
    source = prefix / "lib/libdemo.1.dylib"
    source.write_bytes(b"native library")
    identity = {
        "name": "demo",
        "version": "1.2",
        "build": "h123_0",
        "subdir": "osx-arm64",
        "license": "GPL-3.0-only",
    }
    (cache / "info/index.json").write_text(json.dumps(identity))
    (cache / "info/licenses/COPYING").write_bytes(b"Exact provider notice\r\n")
    (cache / "info/recipe/meta.yaml").write_bytes(
        b"source:\n  url: https://example.invalid/demo.tar.gz\n"
    )
    (cache / "info/about.json").write_text('{"home": "https://example.invalid"}')
    record: dict[str, object] = {
        **identity,
        "files": ["lib/libdemo.1.dylib"],
        "link": {"source": str(cache)},
        "extracted_package_dir": str(cache),
        "url": "https://example.invalid/demo-1.2-h123_0.conda",
        "sha256": "a" * 64,
    }
    result = Installed(
        prefix, cache, prefix / "conda-meta/demo-1.2-h123_0.json", source, record
    )
    result.write()
    return result


def test_exact_identity_is_frozen_and_json_safe(installed: Installed) -> None:
    package = installed.package()
    assert package.identity == "demo-1.2-h123_0"
    assert package.declared_license == "GPL-3.0-only"
    assert package.subdir == "osx-arm64"
    assert package.record_path == str(installed.path)
    assert package.cache_path == str(installed.cache)
    assert json.loads(json.dumps(asdict(package))) == asdict(package)
    with pytest.raises(AttributeError):
        package.name = "different"  # type: ignore[misc]


def test_no_basename_guess_for_unrecorded_file(installed: Installed) -> None:
    other = installed.prefix / "other/libdemo.1.dylib"
    other.parent.mkdir()
    other.write_bytes(b"different")
    assert CondaIndex(installed.prefix).owner(other).status == "unmatched"


def test_unrelated_underscore_package_does_not_block_index(
    installed: Installed,
) -> None:
    record = {
        **installed.record,
        "name": "_anaconda_depends",
        "version": "2024.10",
        "build": "py312_openblas_0",
        "files": [],
    }
    path = installed.path.parent / "_anaconda_depends-2024.10-py312_openblas_0.json"
    path.write_text(json.dumps(record))
    assert (
        CondaIndex(installed.prefix).owner(installed.source).package
        == installed.package()
    )


def test_underscore_package_identity_is_safe_and_matchable(
    installed: Installed,
) -> None:
    installed.path.unlink()
    installed.record["name"] = "_demo"
    installed.path = installed.path.with_name("_demo-1.2-h123_0.json")
    installed.write()
    assert installed.package().identity == "_demo-1.2-h123_0"


def test_large_unrelated_installed_record_is_valid(installed: Installed) -> None:
    record = {
        **installed.record,
        "name": "other",
        "files": [],
        "description": "x" * (4 * 1024 * 1024),
    }
    path = installed.path.parent / "other-1.2-h123_0.json"
    path.write_text(json.dumps(record))
    assert path.stat().st_size > 4 * 1024 * 1024
    assert installed.package().name == "demo"


def test_installed_record_limit_still_rejects_oversize(
    installed: Installed,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(conda_notices, "INSTALLED_RECORD_LIMIT", 1)
    with pytest.raises(ValueError, match="byte limit"):
        CondaIndex(installed.prefix)


@pytest.mark.parametrize("record_alias", (False, True))
def test_alias_and_resolved_target_have_the_same_owner(
    installed: Installed,
    record_alias: bool,
) -> None:
    alias = installed.source.with_name("libdemo.dylib")
    alias.symlink_to(installed.source.name)
    if record_alias:
        installed.record["files"] = ["lib/libdemo.dylib"]
        installed.write()
    index = CondaIndex(installed.prefix)
    assert index.owner(alias).package == index.owner(installed.source).package
    assert index.owner(alias).status == "matched"


def test_ambiguous_recorded_alias_owner_is_not_chosen(installed: Installed) -> None:
    alias = installed.source.with_name("libdemo.dylib")
    alias.symlink_to(installed.source.name)
    record = {**installed.record, "name": "other", "files": ["lib/libdemo.dylib"]}
    (installed.path.parent / "other-1.2-h123_0.json").write_text(json.dumps(record))
    owner = CondaIndex(installed.prefix).owner(installed.source)
    assert owner.status == "ambiguous" and owner.package is None
    assert owner.candidates == ("demo-1.2-h123_0", "other-1.2-h123_0")


def test_index_reads_installed_metadata_once(installed: Installed) -> None:
    index = CondaIndex(installed.prefix)
    installed.path.write_text("malformed later")
    assert index.owner(installed.source).status == "matched"


def test_same_file_claims_retain_both_complete_package_records(
    installed: Installed,
) -> None:
    other = {**installed.record, "name": "another", "license": "MIT"}
    other_path = installed.path.parent / "another-1.2-h123_0.json"
    other_path.write_text(json.dumps(other))
    owner = CondaIndex(installed.prefix).owner(installed.source)
    assert owner.status == "ambiguous" and owner.package is None
    assert (
        tuple(package.identity for package in owner.candidate_packages)
        == owner.candidates
    )
    assert tuple(package.record_path for package in owner.candidate_packages) == (
        str(other_path),
        str(installed.path),
    )
    assert tuple(package.declared_license for package in owner.candidate_packages) == (
        "MIT",
        "GPL-3.0-only",
    )
    assert all(
        package.record_sha256.startswith("sha256:")
        for package in owner.candidate_packages
    )


def test_missing_record_and_missing_index_are_explicit(installed: Installed) -> None:
    installed.path.unlink()
    assert CondaIndex(installed.prefix).owner(installed.source).status == "unmatched"
    installed.path.parent.rmdir()
    assert (
        CondaIndex(installed.prefix).owner(installed.source).status
        == "lookup_unavailable"
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("name", "../demo"),
        ("version", "/1.2"),
        ("build", "x/y"),
        ("subdir", None),
        ("license", []),
        ("files", "lib/demo"),
        ("files", ["../outside"]),
        ("files", ["/lib/demo"]),
        ("files", ["lib//demo"]),
        ("files", ["lib\\demo"]),
        ("files", ["lib/\x00demo"]),
        ("files", [None]),
        ("link", "cache"),
        ("link", {"source": "relative"}),
    ],
)
def test_malformed_records_do_not_become_silent_matches(
    installed: Installed,
    field: str,
    value: object,
) -> None:
    installed.record[field] = value
    installed.write()
    with pytest.raises(ValueError):
        CondaIndex(installed.prefix)


def test_conflicting_cache_locations_are_rejected(installed: Installed) -> None:
    installed.record["extracted_package_dir"] = str(installed.cache.parent / "other")
    installed.write()
    with pytest.raises(ValueError, match="locations disagree"):
        CondaIndex(installed.prefix)


def test_record_filename_must_match_identity(installed: Installed) -> None:
    installed.record["name"] = "other"
    installed.write()
    with pytest.raises(ValueError, match="filename"):
        CondaIndex(installed.prefix)


def test_duplicate_metadata_keys_are_rejected(installed: Installed) -> None:
    installed.path.write_text('{"name":"demo","name":"other"}')
    with pytest.raises(ValueError, match="Duplicate"):
        CondaIndex(installed.prefix)


def test_record_symlink_is_not_trusted(installed: Installed, tmp_path: Path) -> None:
    outside = tmp_path / "record.json"
    installed.path.rename(outside)
    installed.path.symlink_to(outside)
    with pytest.raises(ValueError, match="canonical"):
        CondaIndex(installed.prefix)


def test_source_escape_and_relative_input_are_rejected(
    installed: Installed,
    tmp_path: Path,
) -> None:
    outside = tmp_path / "outside.dylib"
    outside.write_bytes(b"other")
    installed.source.unlink()
    installed.source.symlink_to(outside)
    index = CondaIndex(installed.prefix)
    with pytest.raises(ValueError, match="inside"):
        index.owner(installed.source)
    with pytest.raises(ValueError, match="absolute"):
        index.owner(Path("lib/demo"))
