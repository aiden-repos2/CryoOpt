"""Only the prepared notice snapshot may enter or remain in a signed bundle."""

import json
from pathlib import Path
from typing import Any

import pytest
from tests.unit._qtbase_bundle_fixture import bundle_tree, selected_runtime, source_tree
from tools.desktop import qtbase_bundle_notices as notices
from tools.desktop.qtbase_bundle_snapshot import digest, snapshot


@pytest.fixture
def prepared(tmp_path: Path) -> notices.QtBaseSupplement:
    output = tmp_path / "build"
    context = selected_runtime(output)
    result = notices.prepare_qtbase_notices(
        source_tree(tmp_path / "source"), output, context
    )
    assert result is not None
    return result


def test_copy_is_exact_and_keeps_existing_notices(
    tmp_path: Path, prepared: notices.QtBaseSupplement
) -> None:
    bundle = bundle_tree(tmp_path / "CryoOpt.app")
    notices.add_qtbase_notices(bundle, prepared)
    target = bundle / "Contents/Resources/cryoopt-notices/qtbase"
    private = snapshot(prepared.root, prepared.files)
    for name, payload in private.items():
        if name.startswith("source/"):
            assert (target / name).read_bytes() == payload
    inventory = (target / "inventory.json").read_bytes()
    association = (target / "association.json").read_bytes()
    encoded_path = json.dumps(str(tmp_path))[1:-1].encode()
    assert encoded_path not in inventory + association
    assert encoded_path in private["association.json"]
    record = json.loads(association)
    assert record["inventory"]["sha256"] == digest(inventory)
    assert (
        record["runtime"]["original_manifest"]["sha256"]
        == json.loads(private["association.json"])["runtime"]["original_manifest"][
            "sha256"
        ]
    )
    assert (target.parent / "existing.txt").read_bytes() == b"keep"
    assert not (bundle / "Contents/cryoopt-notices").exists()
    notices.verify_qtbase_notices(bundle, prepared)


@pytest.mark.parametrize("kind", ["file", "directory", "link"])
def test_existing_bundle_destination_is_preserved(
    tmp_path: Path, prepared: notices.QtBaseSupplement, kind: str
) -> None:
    bundle = bundle_tree(tmp_path / "CryoOpt.app")
    target = bundle / "Contents/Resources/cryoopt-notices/qtbase"
    if kind == "file":
        target.write_bytes(b"keep")
    elif kind == "directory":
        target.mkdir()
        (target / "keep").write_bytes(b"keep")
    else:
        target.symlink_to("missing")
    with pytest.raises(FileExistsError):
        notices.add_qtbase_notices(bundle, prepared)
    if kind == "file":
        assert target.read_bytes() == b"keep"
    elif kind == "directory":
        assert (target / "keep").read_bytes() == b"keep"
    else:
        assert target.readlink() == Path("missing")


@pytest.mark.parametrize("name", ["Resources", "cryoopt-notices"])
def test_linked_destination_parent_is_rejected(
    tmp_path: Path, prepared: notices.QtBaseSupplement, name: str
) -> None:
    bundle = bundle_tree(tmp_path / "CryoOpt.app")
    parent = bundle / "Contents/Resources"
    if name == "cryoopt-notices":
        parent /= name
    saved = tmp_path / "preserved"
    parent.rename(saved)
    parent.symlink_to(saved, target_is_directory=True)
    with pytest.raises(ValueError, match="canonical"):
        notices.add_qtbase_notices(bundle, prepared)
    assert not (saved / "qtbase").exists()


@pytest.mark.parametrize(
    "kind", ["payload", "inventory", "association", "record", "extra", "empty-dir"]
)
def test_staged_mutations_are_rejected_before_bundle_write(
    tmp_path: Path, prepared: notices.QtBaseSupplement, kind: str
) -> None:
    bundle = bundle_tree(tmp_path / "CryoOpt.app")
    names = {
        "payload": "source/LICENSES/MIT.txt",
        "inventory": "inventory.json",
        "association": "association.json",
        "extra": "extra.txt",
    }
    if kind == "record":
        prepared.record_path.write_bytes(b"changed")
    elif kind == "empty-dir":
        (prepared.root / "extra-dir").mkdir()
    else:
        (prepared.root / names[kind]).write_bytes(b"changed")
    with pytest.raises(ValueError):
        notices.add_qtbase_notices(bundle, prepared)
    assert not (bundle / "Contents/Resources/cryoopt-notices/qtbase").exists()


@pytest.mark.parametrize(
    "kind", ["inside", "outside", "dangling", "cycle", "directory"]
)
def test_staged_links_are_rejected(
    tmp_path: Path, prepared: notices.QtBaseSupplement, kind: str
) -> None:
    bundle = bundle_tree(tmp_path / "CryoOpt.app")
    path = prepared.root / "source/LICENSES/MIT.txt"
    if kind == "directory":
        path = path.parent
        saved = prepared.root / "saved"
        path.rename(saved)
        path.symlink_to(saved, target_is_directory=True)
    else:
        path.unlink()
        if kind == "outside":
            target = tmp_path / "outside.txt"
            target.write_bytes(b"Notice exact bytes\r\n")
        else:
            target = {
                "inside": prepared.root / "source/.cmake.conf",
                "dangling": Path("absent"),
                "cycle": path,
            }[kind]
        path.symlink_to(target)
    with pytest.raises((ValueError, RuntimeError, OSError)):
        notices.add_qtbase_notices(bundle, prepared)
    assert not (bundle / "Contents/Resources/cryoopt-notices/qtbase").exists()


@pytest.mark.parametrize("location", ["source", "bundle"])
def test_mutation_during_copy_is_detected_and_evidence_preserved(
    tmp_path: Path,
    prepared: notices.QtBaseSupplement,
    monkeypatch: pytest.MonkeyPatch,
    location: str,
) -> None:
    bundle = bundle_tree(tmp_path / "CryoOpt.app")
    target = bundle / "Contents/Resources/cryoopt-notices/qtbase"
    original = notices.verify_qtbase_notices

    def changed(bundle: Path, supplement: notices.QtBaseSupplement | None) -> None:
        root = prepared.root if location == "source" else target
        (root / "source/LICENSES/MIT.txt").write_bytes(b"changed")
        original(bundle, supplement)

    monkeypatch.setattr(notices, "verify_qtbase_notices", changed)
    with pytest.raises(ValueError, match="changed"):
        notices.add_qtbase_notices(bundle, prepared)
    assert target.is_dir()
    assert (target.parent / "existing.txt").read_bytes() == b"keep"


@pytest.mark.parametrize(
    "name", ["source/LICENSES/MIT.txt", "inventory.json", "association.json"]
)
def test_post_signing_verification_detects_changed_bundle_files(
    tmp_path: Path, prepared: notices.QtBaseSupplement, name: str
) -> None:
    bundle = bundle_tree(tmp_path / "CryoOpt.app")
    notices.add_qtbase_notices(bundle, prepared)
    target = bundle / "Contents/Resources/cryoopt-notices/qtbase"
    (target / name).write_bytes(b"changed by signing")
    with pytest.raises(ValueError, match="changed"):
        notices.verify_qtbase_notices(bundle, prepared)


def test_read_permission_failure_propagates_without_bundle_write(
    tmp_path: Path,
    prepared: notices.QtBaseSupplement,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bundle = bundle_tree(tmp_path / "CryoOpt.app")
    original = Path.open
    error = PermissionError("approval required")

    def denied(path: Path, *args: Any, **kwargs: Any) -> Any:
        if path == prepared.record_path:
            raise error
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", denied)
    with pytest.raises(PermissionError) as caught:
        notices.add_qtbase_notices(bundle, prepared)
    assert caught.value is error
    assert not (bundle / "Contents/Resources/cryoopt-notices/qtbase").exists()
