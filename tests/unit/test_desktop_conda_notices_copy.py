"""Notice copying preserves provider bytes and rejects mismatched cached inputs."""

import json
from pathlib import Path
from typing import cast

import pytest
from tests.unit.test_desktop_conda_notices import Installed
from tests.unit.test_desktop_conda_notices import installed as installed
from tools.desktop import conda_notice_files as files
from tools.desktop.conda_notices import copy_package_notices


def test_exact_notices_recipe_and_metadata_are_copied(
    installed: Installed,
    tmp_path: Path,
) -> None:
    package = installed.package()
    destination = tmp_path / "output"
    record = copy_package_notices(package, destination)
    assert record["status"] == "collected" and record["missing"] == []
    assert record["declared_license"] == "GPL-3.0-only"
    assert record["record_sha256"] == files.digest(installed.path.read_bytes())
    copied = cast(dict[str, dict[str, object]], record["files"])
    assert set(copied) == {
        "installed-record.json",
        "info/index.json",
        "info/about.json",
        "info/licenses/COPYING",
        "info/recipe/meta.yaml",
    }
    for relative, item in copied.items():
        source = Path(str(item["source_path"]))
        payload = source.read_bytes()
        assert (destination / relative).read_bytes() == payload
        assert item["sha256"] == files.digest(payload)
        assert item["bytes"] == len(payload)
    assert json.loads(json.dumps(record)) == record


def test_large_installed_record_uses_shared_limit_through_copy_and_recheck(
    installed: Installed,
    tmp_path: Path,
) -> None:
    installed.record["description"] = "x" * (4 * 1024 * 1024)
    installed.write()
    assert installed.path.stat().st_size > 4 * 1024 * 1024
    assert files.INSTALLED_RECORD_LIMIT == 32 * 1024 * 1024
    assert files._FILE_LIMIT == 2 * 1024 * 1024
    destination = tmp_path / "output"
    record = copy_package_notices(installed.package(), destination)
    assert record["status"] == "collected"
    assert (
        destination / "installed-record.json"
    ).read_bytes() == installed.path.read_bytes()


def test_copy_retains_an_installed_record_size_limit(
    installed: Installed,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    package = installed.package()
    monkeypatch.setattr(files, "INSTALLED_RECORD_LIMIT", 1)
    with pytest.raises(ValueError, match="byte limit"):
        copy_package_notices(package, tmp_path / "output")
    assert not (tmp_path / "output").exists()


@pytest.mark.parametrize("only_empty_recipe", (False, True))
def test_empty_recipe_files_are_preserved_not_reported_missing(
    installed: Installed,
    tmp_path: Path,
    only_empty_recipe: bool,
) -> None:
    recipe = installed.cache / "info/recipe"
    (recipe / "build_static.bat").write_bytes(b"")
    if only_empty_recipe:
        (recipe / "meta.yaml").unlink()
    destination = tmp_path / "output"
    record = copy_package_notices(installed.package(), destination)
    assert record["status"] == "collected" and record["missing"] == []
    assert (destination / "info/recipe/build_static.bat").read_bytes() == b""
    copied = cast(dict[str, dict[str, object]], record["files"])
    assert copied["info/recipe/build_static.bat"]["bytes"] == 0


@pytest.mark.parametrize("kind", ("cache", "index", "license", "empty", "recipe"))
def test_missing_input_is_explicit_without_substitution(
    installed: Installed,
    tmp_path: Path,
    kind: str,
) -> None:
    expected = {
        "cache": "cache",
        "index": "info/index.json",
        "license": "info/licenses",
        "empty": "info/licenses/COPYING:empty",
        "recipe": "info/recipe",
    }[kind]
    if kind == "cache":
        installed.record.pop("link")
        installed.record.pop("extracted_package_dir")
        installed.write()
    elif kind == "index":
        (installed.cache / "info/index.json").unlink()
    elif kind == "empty":
        (installed.cache / "info/licenses/COPYING").write_bytes(b" \r\n")
    else:
        relative = (
            "info/licenses/COPYING" if kind == "license" else "info/recipe/meta.yaml"
        )
        (installed.cache / relative).unlink()
    record = copy_package_notices(installed.package(), tmp_path / "output")
    assert record["status"] == "partial" and expected in cast(
        list[str], record["missing"]
    )


@pytest.mark.parametrize("key", ("name", "version", "build", "subdir", "license"))
def test_wrong_cached_package_cannot_supply_notices(
    installed: Installed,
    tmp_path: Path,
    key: str,
) -> None:
    index = installed.cache / "info/index.json"
    record = json.loads(index.read_text())
    record[key] = "other"
    index.write_text(json.dumps(record))
    destination = tmp_path / "output"
    with pytest.raises(ValueError, match="disagrees"):
        copy_package_notices(installed.package(), destination)
    assert not destination.exists()


def test_installed_record_change_invalidates_lookup(
    installed: Installed,
    tmp_path: Path,
) -> None:
    package = installed.package()
    installed.record["license"] = "changed"
    installed.write()
    with pytest.raises(ValueError, match="changed after"):
        copy_package_notices(package, tmp_path / "output")


@pytest.mark.parametrize(
    "relative",
    ("info/licenses", "info/licenses/COPYING", "info/recipe", "info/index.json"),
)
def test_external_cached_links_are_rejected(
    installed: Installed,
    tmp_path: Path,
    relative: str,
) -> None:
    path = installed.cache / relative
    outside = tmp_path / "external"
    path.rename(outside)
    path.symlink_to(outside, target_is_directory=outside.is_dir())
    with pytest.raises(ValueError):
        copy_package_notices(installed.package(), tmp_path / "output")


def test_existing_destination_is_preserved(
    installed: Installed, tmp_path: Path
) -> None:
    destination = tmp_path / "output"
    destination.mkdir()
    marker = destination / "keep.txt"
    marker.write_bytes(b"original")
    with pytest.raises(FileExistsError):
        copy_package_notices(installed.package(), destination)
    assert marker.read_bytes() == b"original" and list(destination.iterdir()) == [
        marker
    ]


def test_dangling_destination_link_is_preserved(
    installed: Installed, tmp_path: Path
) -> None:
    destination = tmp_path / "output"
    destination.symlink_to(tmp_path / "missing")
    with pytest.raises(FileExistsError):
        copy_package_notices(installed.package(), destination)
    assert destination.is_symlink()


@pytest.mark.parametrize("within", ("prefix", "cache"))
def test_copy_never_modifies_provider_directories(
    installed: Installed, within: str
) -> None:
    destination = getattr(installed, within) / "new-output"
    with pytest.raises(ValueError, match="must not modify"):
        copy_package_notices(installed.package(), destination)
    assert not destination.exists()


def test_oversized_notice_fails_before_output(
    installed: Installed,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(files, "_FILE_LIMIT", 1)
    with pytest.raises(ValueError, match="byte limit"):
        copy_package_notices(installed.package(), tmp_path / "output")
    assert not (tmp_path / "output").exists()


def test_input_change_during_planning_is_detected(
    installed: Installed,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = files._read
    copying = installed.cache / "info/licenses/COPYING"

    def changed(path: Path, limit: int) -> bytes:
        result = original(path, limit)
        if path == copying:
            copying.write_bytes(b"different")
        return result

    monkeypatch.setattr(files, "_read", changed)
    with pytest.raises(ValueError, match="changed during"):
        copy_package_notices(installed.package(), tmp_path / "output")
    assert not (tmp_path / "output").exists()


def test_cache_root_symlink_is_not_a_matching_cache(
    installed: Installed,
    tmp_path: Path,
) -> None:
    original = installed.cache
    moved = tmp_path / "moved-cache"
    original.rename(moved)
    original.symlink_to(moved, target_is_directory=True)
    with pytest.raises(ValueError, match="canonical directory"):
        copy_package_notices(installed.package(), tmp_path / "output")


def test_package_set_limit_is_checked_before_writing(
    installed: Installed,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(files, "_TOTAL_LIMIT", 1)
    with pytest.raises(ValueError, match="size limit"):
        copy_package_notices(installed.package(), tmp_path / "output")
    assert not (tmp_path / "output").exists()


def test_permission_denial_propagates_without_creating_output(
    installed: Installed,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    package = installed.package()

    def denied(path: Path, limit: int) -> bytes:
        raise PermissionError("owner approval required")

    monkeypatch.setattr(files, "_read", denied)
    with pytest.raises(PermissionError, match="approval"):
        copy_package_notices(package, tmp_path / "output")
    assert not (tmp_path / "output").exists()
