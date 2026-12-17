import hashlib
import json
import shutil
from importlib import metadata
from pathlib import Path

import pytest
from tools.desktop import build_inventory
from tools.desktop.supplemental_notices import collect_supplemental_notices

ROOT = Path(__file__).resolve().parents[2]
NOTICES = ROOT / "tools/desktop/notices"


def test_supplemental_payloads_match_the_pinned_upstream_manifest() -> None:
    manifest = json.loads((NOTICES / "manifest.json").read_text())
    assert manifest["version"] == "6.11.2"
    assert manifest["revision"] == "24627cd36e1593adf22eb1f2950e4248e7bcc1ec"
    assert len(manifest["files"]) == 7
    inventory = build_inventory.source_inventory(ROOT)
    for item in manifest["files"]:
        source = NOTICES / item["path"]
        assert build_inventory.file_hash(source) == item["sha256"]
        assert inventory[source.relative_to(ROOT).as_posix()] == source.read_bytes()
        assert item["url"] == (
            "https://raw.githubusercontent.com/pyside/pyside-setup/"
            + manifest["revision"]
            + "/"
            + item["path"]
        )


@pytest.mark.parametrize(
    "package", ("pyside6", "pyside6-addons", "pyside6-essentials", "shiboken6")
)
def test_matching_runtime_copies_exact_partial_notices(
    tmp_path: Path, package: str
) -> None:
    destination = tmp_path / package
    destination.mkdir()
    result = collect_supplemental_notices(package, "6.11.2", NOTICES, destination)
    assert result is not None and result["status"] == "partial"
    assert result["remaining"]
    manifest = json.loads((NOTICES / "manifest.json").read_text())
    expected = {}
    for item in manifest["files"]:
        path = destination / "upstream" / item["path"]
        assert path.read_bytes() == (NOTICES / item["path"]).read_bytes()
        expected[path.relative_to(tmp_path).as_posix()] = {
            "sha256": item["sha256"],
            "url": item["url"],
        }
    assert result["files"] == expected


@pytest.mark.parametrize("version", ("6.11.3", "6.12.0", "6.11.2+custom"))
def test_other_versions_never_borrow_the_collected_texts(
    tmp_path: Path, version: str
) -> None:
    destination = tmp_path / "unused"
    result = collect_supplemental_notices("pyside6", version, NOTICES, destination)
    assert result == {
        "status": "version_not_collected",
        "available_version": "6.11.2",
        "files": {},
    }
    assert not destination.exists()


def test_unrelated_distribution_has_no_supplemental_notices(tmp_path: Path) -> None:
    destination = tmp_path / "unused"
    assert collect_supplemental_notices("numpy", "6.11.2", NOTICES, destination) is None
    assert not destination.exists()


@pytest.mark.parametrize("failure", ("hash", "traversal", "absolute", "symlink"))
def test_bad_snapshot_payloads_are_rejected_before_any_copy(
    tmp_path: Path, failure: str
) -> None:
    source = tmp_path / "snapshot"
    source.mkdir()
    payload = b"exact upstream payload\n"
    (source / "license.txt").write_bytes(payload)
    item = {
        "path": "license.txt",
        "sha256": "sha256:" + hashlib.sha256(payload).hexdigest(),
        "url": "https://example.invalid/pinned/license.txt",
    }
    if failure == "hash":
        (source / "license.txt").write_bytes(b"changed\n")
    elif failure == "traversal":
        item["path"] = "../license.txt"
    elif failure == "absolute":
        item["path"] = str(source / "license.txt")
    else:
        (source / "link.txt").symlink_to(tmp_path / "outside.txt")
        item["path"] = "link.txt"
    manifest = json.loads((NOTICES / "manifest.json").read_text())
    manifest["files"] = [item]
    (source / "manifest.json").write_text(json.dumps(manifest))
    destination = tmp_path / "pyside6"
    destination.mkdir()
    with pytest.raises(ValueError, match="supplemental notice"):
        collect_supplemental_notices("pyside6", "6.11.2", source, destination)
    assert not list(destination.iterdir())


def test_build_inventory_retains_wheel_only_missing_flag_and_upstream_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = tmp_path / "pyside6-6.11.2.dist-info"
    package.mkdir()
    (package / "METADATA").write_text("Name: PySide6\nVersion: 6.11.2\n")
    distribution = metadata.Distribution.at(package)
    monkeypatch.setattr(
        build_inventory, "runtime_distributions", lambda: (distribution,)
    )
    output = tmp_path / "notices"
    assert build_inventory.dependency_notices(output, NOTICES) == ("pyside6",)
    record = json.loads((output / "pyside6/package-notice.json").read_text())
    assert record["license_text_missing"] is True and not record["license_files"]
    assert record["supplemental_notices"]["status"] == "partial"
    assert len(record["supplemental_notices"]["files"]) == 7
    assert json.loads((output / "inventory.json").read_text()) == [record]


def test_build_inventory_records_archived_cryoopt_license_without_wheel_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = tmp_path / "cryoopt-0.1.0a3.dist-info"
    package.mkdir()
    (package / "METADATA").write_text(
        "Name: CryoOpt\nVersion: 0.1.0a3\nLicense-Expression: BSD-3-Clause\n"
    )
    distribution = metadata.Distribution.at(package)
    monkeypatch.setattr(
        build_inventory, "runtime_distributions", lambda: (distribution,)
    )
    # Installed wheels also list Python files with "notice" in their names.
    modules = ["third_party_notices.py", "third_party_notices.cpython-312.pyc"]
    for module in modules:
        (tmp_path / module).write_bytes(b"module, not a license")
    (package / "RECORD").write_text("".join(f"{name},,\n" for name in modules))
    source_license = tmp_path / "LICENSE"
    payload = b"archived BSD-3-Clause text\n"
    source_license.write_bytes(payload)

    output = tmp_path / "notices"
    assert build_inventory.dependency_notices(
        output, NOTICES, cryoopt_license=source_license
    ) == ("cryoopt",)

    digest = "sha256:" + hashlib.sha256(payload).hexdigest()
    notice_path = f"cryoopt/{digest[7:19]}-LICENSE"
    record = json.loads((output / "cryoopt/package-notice.json").read_text())
    assert record["source_license"] == {
        "source_path": "LICENSE",
        "notice_path": notice_path,
        "sha256": digest,
        "bytes": len(payload),
    }
    assert record["license_files"] == {notice_path: digest}
    assert record["license_text_missing"] is False
    assert (output / notice_path).read_bytes() == payload
    assert json.loads((output / "inventory.json").read_text()) == [record]


def test_cryoopt_notice_requires_archived_source_license_before_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = tmp_path / "cryoopt-0.1.0a3.dist-info"
    package.mkdir()
    (package / "METADATA").write_text("Name: CryoOpt\nVersion: 0.1.0a3\n")
    monkeypatch.setattr(
        build_inventory,
        "runtime_distributions",
        lambda: (metadata.Distribution.at(package),),
    )
    output = tmp_path / "notices"

    with pytest.raises(ValueError, match="source LICENSE is missing"):
        build_inventory.dependency_notices(output, NOTICES)

    assert not output.exists()


def test_copies_verified_bytes_even_if_source_changes_after_preflight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "snapshot"
    shutil.copytree(NOTICES, source)
    destination = tmp_path / "pyside6"
    destination.mkdir()
    license_path = source / "LICENSES/LGPL-3.0-only.txt"
    original = license_path.read_bytes()
    mkdir = Path.mkdir

    def change_source(
        path: Path, mode: int = 0o777, parents: bool = False, exist_ok: bool = False
    ) -> None:
        if path == destination / "upstream":
            license_path.write_bytes(b"changed after validation\n")
        mkdir(path, mode, parents, exist_ok)

    monkeypatch.setattr(Path, "mkdir", change_source)
    result = collect_supplemental_notices("pyside6", "6.11.2", source, destination)
    assert result is not None and result["status"] == "partial"
    assert license_path.read_bytes() != original
    output = destination / "upstream/LICENSES/LGPL-3.0-only.txt"
    assert output.read_bytes() == original


@pytest.mark.parametrize("version", ["7.0.0", "7.0.1"])
def test_plotly_embedded_notices_follow_the_wheel_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str
) -> None:
    package = tmp_path / f"plotly-{version}.dist-info"
    package.mkdir()
    (package / "METADATA").write_text(f"Name: plotly\nVersion: {version}\n")
    distribution = metadata.Distribution.at(package)
    monkeypatch.setattr(
        build_inventory, "runtime_distributions", lambda: (distribution,)
    )
    output = tmp_path / "notices"
    build_inventory.dependency_notices(output, NOTICES)
    record = json.loads((output / "plotly/package-notice.json").read_text())
    supplement = record["supplemental_notices"]
    if version != "7.0.0":
        assert supplement["status"] == "version_not_collected"
        assert not (output / "plotly/upstream").exists()
        return
    assert supplement["status"] == "partial"
    files = supplement["files"]
    assert "plotly/upstream/MapLibre-GL-JS.txt" in files
    for name, item in files.items():
        assert build_inventory.file_hash(output / name) == item["sha256"]
        assert (output / name).read_bytes() == (
            NOTICES / "plotly" / Path(name).name
        ).read_bytes()
