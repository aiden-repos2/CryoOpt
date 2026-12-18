import hashlib
import io
import json
import shutil
import sys
import tarfile
from pathlib import Path

import pytest
from tools.desktop import webengine_rust_notices as rust
from tools.desktop import webengine_source_notices as notices
from tools.desktop.pyside_source_notices import PACKAGES
from tools.desktop.webengine_source_credits import notice_path

_META = rust.RUST_ROOT + "example/v1/README.chromium"
_LICENSE = rust.RUST_ROOT + "chromium_crates_io/vendor/example-v1/LICENSE-MIT"
_NOTICE = rust.RUST_ROOT + "chromium_crates_io/vendor/example-v1/NOTICE.txt"
_METADATA = (
    b"Name: example\nVersion: 1.0\nLicense: MIT\n"
    b"License File: //third_party/rust/chromium_crates_io/vendor/"
    b"example-v1/LICENSE-MIT\nShipped: yes\n"
)


def _inputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    entries: list[tuple[str, bytes, bytes]] | None = None,
) -> tuple[Path, Path]:
    archive_path = tmp_path / notices.ARCHIVE_NAME
    base = {path: b"source notice\n" for path in notices.SOURCE_FILES}
    base[".cmake.conf"] = b'set(QT_REPO_MODULE_VERSION "6.11.2")\n'
    with tarfile.open(archive_path, "w:xz") as archive:
        for path, payload, kind in [
            *((path, payload, tarfile.REGTYPE) for path, payload in base.items()),
            *(
                entries
                if entries is not None
                else [
                    (_META, _METADATA, tarfile.REGTYPE),
                    (_LICENSE, b"MIT example license\n", tarfile.REGTYPE),
                    (_NOTICE, b"Example attribution\n", tarfile.REGTYPE),
                ]
            ),
        ]:
            member = tarfile.TarInfo(f"{notices.ROOT}/{path}")
            member.type = kind
            member.size = len(payload) if kind == tarfile.REGTYPE else 0
            member.linkname = "elsewhere" if kind == tarfile.SYMTYPE else ""
            archive.addfile(member, io.BytesIO(payload))
    monkeypatch.setattr(
        notices,
        "ARCHIVE_SHA256",
        "sha256:" + hashlib.sha256(archive_path.read_bytes()).hexdigest(),
    )
    destination = tmp_path / "notices"
    destination.mkdir()
    (destination / "inventory.json").write_text(
        json.dumps([{"name": name, "version": "6.11.2"} for name in PACKAGES])
    )
    return archive_path, destination


def test_rust_metadata_and_raw_notices_are_collected_without_binary_claim(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive, destination = _inputs(tmp_path, monkeypatch)
    result = notices.collect_webengine_source_notices(archive, destination)
    summary = result["rust_source_notices"]
    assert isinstance(summary, dict)
    assert summary["status"] == "collected_conservative"
    assert summary["scope"] == "conservative_rust_source_tree_not_vendor_gn"
    assert summary["binary_inclusion"] == "not_verified"
    assert summary["metadata_files"] == summary["referenced_license_files"] == 1
    assert summary["license_notice_files"] == 2
    assert summary["members"] == sorted((_META, _LICENSE, _NOTICE))
    metadata_path = (
        "source/rust/example/v1/README.chromium"
        if sys.platform == "win32"
        else "source/" + _META
    )
    assert (destination / "webengine-source" / metadata_path).read_bytes() == _METADATA
    assert isinstance(result["files"], list)
    for record in result["files"]:
        payload = (destination / record["notice_path"]).read_bytes()
        assert record["bytes"] == len(payload)
        assert record["sha256"] == "sha256:" + hashlib.sha256(payload).hexdigest()


def test_all_declared_license_choices_and_supplemental_copying_are_preserved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    apache = _LICENSE.removesuffix("MIT") + "APACHE"
    copying = _LICENSE.rsplit("/", 1)[0] + "/COPYING"
    metadata = _METADATA.replace(
        b"LICENSE-MIT\n",
        (
            "LICENSE-MIT,//" + apache.removeprefix("src/3rdparty/chromium/") + "\n"
        ).encode(),
    )
    archive, destination = _inputs(
        tmp_path,
        monkeypatch,
        [
            (path, data, tarfile.REGTYPE)
            for path, data in (
                (_META, metadata),
                (_LICENSE, b"MIT\n"),
                (apache, b"Apache\n"),
                (copying, b"Additional copied terms\n"),
                (_NOTICE, b"Attribution\n"),
            )
        ],
    )
    summary = notices.collect_webengine_source_notices(archive, destination)[
        "rust_source_notices"
    ]
    assert isinstance(summary, dict)
    assert summary["referenced_license_files"] == 2
    assert summary["license_notice_files"] == 4


@pytest.mark.parametrize(
    "failure",
    (
        "duplicate_metadata",
        "duplicate_license",
        "missing_license",
        "symlink",
        "directory",
        "device",
        "unsafe_member",
        "parent_reference",
        "absolute_reference",
        "outside_rust_reference",
        "duplicate_reference",
        "missing_field",
        "empty_field",
        "duplicate_field",
        "invalid_utf8",
        "no_metadata",
        "empty_license",
        "file_limit",
        "member_limit",
        "payload_limit",
    ),
)
def test_invalid_rust_members_or_references_fail_before_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    metadata, path, kind = _METADATA, _LICENSE, tarfile.REGTYPE
    if failure == "parent_reference":
        metadata = b"License File: ../LICENSE\n"
    elif failure == "absolute_reference":
        metadata = b"License File: /outside/LICENSE\n"
    elif failure == "outside_rust_reference":
        metadata = b"License File: //third_party/elsewhere/LICENSE\n"
    elif failure == "duplicate_reference":
        value = _METADATA.decode().split("License File: ")[1].splitlines()[0]
        metadata = f"License File: {value},{value}\n".encode()
    elif failure == "missing_field":
        metadata = b"Name: no license field\n"
    elif failure == "empty_field":
        metadata = b"License File: \nShipped: yes\n"
    elif failure == "duplicate_field":
        metadata += _METADATA
    elif failure == "invalid_utf8":
        metadata = b"\xff"
    elif failure in ("symlink", "directory", "device"):
        kind = {
            "symlink": tarfile.SYMTYPE,
            "directory": tarfile.DIRTYPE,
            "device": tarfile.CHRTYPE,
        }[failure]
    elif failure == "unsafe_member":
        path = rust.RUST_ROOT + "../LICENSE"
    entries = [(_META, metadata, tarfile.REGTYPE)]
    if failure == "no_metadata":
        entries.clear()
    if failure != "missing_license":
        entries.append(
            (path, b"" if failure == "empty_license" else b"license\n", kind)
        )
    if failure.startswith("duplicate_") and failure in (
        "duplicate_metadata",
        "duplicate_license",
    ):
        entries.append(entries[0 if failure == "duplicate_metadata" else 1])
    archive, destination = _inputs(tmp_path, monkeypatch, entries)
    if failure.endswith("_limit"):
        monkeypatch.setattr(rust, failure.upper(), 1)
    with pytest.raises(ValueError):
        notices.collect_webengine_source_notices(archive, destination)
    assert not (destination / "webengine-source").exists()


@pytest.mark.parametrize(
    "failure",
    (
        None,
        "payload",
        "metadata",
        "missing",
        "extra",
        "link",
        "summary",
        "summary_type",
        "path",
        "duplicate",
    ),
)
@pytest.mark.parametrize("app", (True, False))
def test_rust_packaged_inventory_is_exact_and_tampering_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str | None, app: bool
) -> None:
    archive, destination = _inputs(tmp_path, monkeypatch)
    notices.collect_webengine_source_notices(archive, destination)
    bundle = tmp_path / ("CryoOpt.app" if app else "CryoOpt")
    packaged = bundle / (
        "Contents/Resources/cryoopt-notices/webengine-source"
        if app
        else "_internal/cryoopt-notices/webengine-source"
    )
    source = destination / "webengine-source"
    shutil.copytree(source, packaged)
    if failure in ("payload", "metadata", "missing", "extra", "link"):
        target = packaged / notice_path(_META if failure == "metadata" else _LICENSE)
        if failure in ("payload", "metadata"):
            target.write_bytes(b"changed\n")
        elif failure == "missing":
            target.unlink()
        elif failure == "extra":
            (target.parent / "LICENSE-extra").write_bytes(b"unexpected\n")
        else:
            target.unlink()
            target.symlink_to(_NOTICE)
    elif failure is not None:
        path = source / "inventory.json"
        record = json.loads(path.read_bytes())
        summary = record["rust_source_notices"]
        if failure == "summary":
            summary["binary_inclusion"] = "verified"
        elif failure == "summary_type":
            summary["metadata_files"] = True
        elif failure == "path":
            summary["members"][0] = "../escape"
        else:
            summary["members"].append(summary["members"][0])
        path.write_text(json.dumps(record))
    if failure is None:
        notices.verify_bundled_webengine_notices(bundle, destination)
    else:
        with pytest.raises(ValueError):
            notices.verify_bundled_webengine_notices(bundle, destination)


def test_packaged_rust_summary_rechecks_aggregate_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive, destination = _inputs(tmp_path, monkeypatch)
    result = notices.collect_webengine_source_notices(archive, destination)
    monkeypatch.setattr(rust, "PAYLOAD_LIMIT", len(_METADATA))
    with pytest.raises(ValueError, match="payload limit"):
        rust.verify_rust_summary(
            result["rust_source_notices"], destination / "webengine-source"
        )
