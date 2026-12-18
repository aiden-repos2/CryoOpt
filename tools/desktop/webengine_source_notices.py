"""Copy pinned WebEngine source notices with explicit partial coverage."""

import json
import re
import stat
import tarfile
from pathlib import Path, PurePosixPath

from tools.desktop import webengine_rust_notices as rust
from tools.desktop.build_inventory import file_hash, write_json
from tools.desktop.pyside_source_notices import _wheel_versions
from tools.desktop.webengine_source_credits import (
    bounded_bytes,
    credits_inputs,
    digest,
    notice_path,
    source_path,
    target_os,
)

VERSION = "6.11.2"
ROOT = f"qtwebengine-everywhere-src-{VERSION}"
ARCHIVE_NAME = f"{ROOT}.tar.xz"
ARCHIVE_SHA256 = (
    "sha256:6101c1aa00ff933d1b65ee5d167f76e8d71b9ac5b378b0111277723ebda7c163"
)
ARCHIVE_URL = (
    f"https://download.qt.io/archive/qt/6.11/{VERSION}/submodules/{ARCHIVE_NAME}"
)
SOURCE_FILES = (
    ".cmake.conf",
    "LICENSES/LGPL-3.0-only.txt",
    "LICENSES/GPL-2.0-only.txt",
    "LICENSES/GPL-3.0-only.txt",
    "LICENSES/Qt-GPL-exception-1.0.txt",
    "LICENSES/BSD-3-Clause.txt",
    "LICENSES/Apache-2.0.txt",
    "LICENSES/MIT.txt",
    "src/3rdparty/chromium/LICENSE",
    "src/3rdparty/chromium/base/third_party/icu/LICENSE",
    "src/3rdparty/chromium/v8/third_party/inspector_protocol/LICENSE",
    "src/3rdparty/chromium/third_party/devtools-frontend/src/front_end/"
    "third_party/vscode.web-custom-data/package/LICENSE.md",
    "src/core/api/qwebenginepage.h",
    "src/webenginewidgets/api/qwebengineview.h",
)
OPTIONAL_SOURCE_FILES = (
    "src/3rdparty/chromium/third_party/spirv-headers/README.chromium",
    "src/3rdparty/chromium/third_party/spirv-headers/LICENSE",
    "src/3rdparty/chromium/third_party/spirv-headers/src/LICENSE",
)
_ARCHIVE_LIMIT = 1024 * 1024 * 1024
_FILE_LIMIT = 8 * 1024 * 1024
_EXPANDED_LIMIT = 8 * 1024 * 1024 * 1024
_MEMBER_LIMIT = 500_000
_PAYLOAD_LIMIT = 64 * 1024 * 1024


def _archive_texts(
    path: Path, inputs: dict[str, tuple[str, int | None]]
) -> dict[str, bytes]:
    selected = set(SOURCE_FILES + OPTIONAL_SOURCE_FILES)
    wanted = selected | inputs.keys()
    payloads: dict[str, bytes] = {}
    expanded = total = rust_total = 0
    rust_paths: set[str] = set()
    with tarfile.open(path, "r|xz") as archive:
        for count, member in enumerate(archive, start=1):
            expanded += member.size
            if count > _MEMBER_LIMIT or member.size < 0 or expanded > _EXPANDED_LIMIT:
                raise ValueError("WebEngine source archive exceeds collection limits")
            prefix = ROOT + "/"
            relative = member.name.removeprefix(prefix)
            if not member.name.startswith(prefix):
                continue
            rust_notice = rust.is_rust_notice(relative)
            if relative not in wanted and not rust_notice:
                continue
            if (
                relative in payloads
                or not member.isfile()
                or not 0
                < member.size
                <= (rust.FILE_LIMIT if rust_notice else _FILE_LIMIT)
            ):
                raise ValueError(f"WebEngine source member is invalid: {relative}")
            stream = archive.extractfile(member)
            if stream is None:
                raise ValueError(f"WebEngine source member cannot be read: {relative}")
            with stream:
                payload = stream.read(_FILE_LIMIT + 1)
            total += len(payload)
            if rust_notice:
                rust_paths.add(relative)
                rust_total += len(payload)
                if (
                    len(rust_paths) > rust.MEMBER_LIMIT
                    or rust_total > rust.PAYLOAD_LIMIT
                ):
                    raise ValueError("Rust source notices exceed collection limits")
            if len(payload) != member.size or total > _PAYLOAD_LIMIT:
                raise ValueError("WebEngine source payload changed or exceeds limits")
            if relative in inputs:
                expected, size = inputs[relative]
                if digest(payload) != expected or (
                    size is not None and len(payload) != size
                ):
                    raise ValueError(
                        f"WebEngine credits source input differs: {relative}"
                    )
            payloads[relative] = payload
    missing = (set(SOURCE_FILES) | inputs.keys()) - payloads.keys()
    if missing:
        raise ValueError(f"WebEngine source members are missing: {sorted(missing)}")
    versions = re.findall(
        rb'set\(QT_REPO_MODULE_VERSION "([^"]+)"\)', payloads[".cmake.conf"]
    )
    if versions != [VERSION.encode()]:
        raise ValueError("WebEngine source module version differs from pinned archive")
    rust.rust_summary({path: payloads[path] for path in rust_paths})
    return {
        relative: payload
        for relative, payload in payloads.items()
        if relative in selected or relative in rust_paths
    }


def collect_webengine_source_notices(
    archive_path: Path, notices: Path, *, source_credits: Path | None = None
) -> dict[str, object]:
    """Collect unmodified source texts; never execute source or approve coverage."""
    target = notices / "webengine-source"
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"WebEngine source notice destination exists: {target}")
    if (
        archive_path.name != ARCHIVE_NAME
        or archive_path.is_symlink()
        or not stat.S_ISREG(archive_path.stat().st_mode)
        or not 0 < archive_path.stat().st_size <= _ARCHIVE_LIMIT
        or file_hash(archive_path) != ARCHIVE_SHA256
    ):
        raise ValueError("WebEngine source archive identity differs from pinned 6.11.2")
    versions = _wheel_versions(notices)
    credits, inputs = (
        ({}, {})
        if source_credits is None
        else credits_inputs(source_credits, ARCHIVE_SHA256)
    )
    texts = _archive_texts(archive_path, inputs)
    if file_hash(archive_path) != ARCHIVE_SHA256:
        raise ValueError("WebEngine source archive changed while collecting notices")
    if source_credits is not None and (credits, inputs) != credits_inputs(
        source_credits, ARCHIVE_SHA256
    ):
        raise ValueError("WebEngine source credits changed while collecting notices")
    members = {notice_path(name): f"{ROOT}/{name}" for name in texts}
    if len(members) != len(texts):
        raise ValueError("WebEngine notice paths collide")
    payloads = {notice_path(name): payload for name, payload in texts.items()}
    if credits:
        # Raw generator logs include local commands, working directories and paths.
        html = "credits/chromium-credits.html"
        payloads[html] = credits[html]
        evidence = {
            "target_os": target_os(),
            "inputs": {
                member: {"sha256": sha, "bytes": size}
                for member, (sha, size) in inputs.items()
            },
            "records": {
                PurePosixPath(path).name: digest(data)
                for path, data in credits.items()
                if path != html
            },
        }
        payloads["credits/verified-inputs.json"] = (
            json.dumps(evidence, sort_keys=True, indent=2) + "\n"
        ).encode()
    target.mkdir()
    files = []
    for relative, payload in sorted(payloads.items()):
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as stream:
            stream.write(payload)
        if file_hash(destination) != digest(payload):
            raise ValueError(f"Copied WebEngine source notice differs: {relative}")
        files.append(
            {
                "notice_path": f"webengine-source/{relative}",
                "archive_member": members.get(relative),
                "sha256": digest(payload),
                "bytes": len(payload),
            }
        )
    result: dict[str, object] = {
        "schema_version": 1,
        "status": "partial_source_notice_candidate",
        "binary_source_match": "not_verified",
        "archive": {
            "version": VERSION,
            "sha256": ARCHIVE_SHA256,
            "name": ARCHIVE_NAME,
            "official_source_url": ARCHIVE_URL,
        },
        "wheel_versions": versions,
        "files": files,
        "source_credits": {
            "status": "collected_partial" if credits else "pending",
            "scope": "conservative_source_tree_not_exact_binary",
            "source_inputs_verified": len(inputs),
        },
        "optional_members_absent": sorted(set(OPTIONAL_SOURCE_FILES) - texts.keys()),
        "rust_source_notices": rust.rust_summary(
            {path: data for path, data in texts.items() if rust.is_rust_notice(path)}
        ),
        "limitations": [
            "Selected source texts and conservative credits are not a complete "
            "binary notice inventory.",
            "Archive and package versions do not prove the vendor binary was "
            "built from this archive.",
            "This collection does not approve redistribution or prove legal "
            "compliance.",
        ],
    }
    write_json(target / "inventory.json", result)
    return result


def verify_bundled_webengine_notices(bundle: Path, notices: Path) -> None:
    """Verify the optional collected notice set survived packaging unchanged."""
    source = notices / "webengine-source"
    if not source.exists() and not source.is_symlink():
        return
    target = bundle / (
        "Contents/Resources/cryoopt-notices/webengine-source"
        if bundle.suffix == ".app"
        else "_internal/cryoopt-notices/webengine-source"
    )
    if any(root.is_symlink() or not root.is_dir() for root in (source, target)):
        raise ValueError("WebEngine source notices are missing from the bundle")
    record = json.loads(bounded_bytes(source / "inventory.json", 2 * 1024 * 1024))
    if (
        not isinstance(record, dict)
        or record.get("schema_version") != 1
        or record.get("status") != "partial_source_notice_candidate"
        or record.get("binary_source_match") != "not_verified"
        or not isinstance(record.get("archive"), dict)
        or record.get("archive", {}).get("sha256") != ARCHIVE_SHA256
        or record.get("archive", {}).get("version") != VERSION
        or record.get("wheel_versions") != _wheel_versions(notices)
        or not isinstance(record.get("files"), list)
        or len(record["files"])
        > len(SOURCE_FILES + OPTIONAL_SOURCE_FILES) + 2 + rust.MEMBER_LIMIT
    ):
        raise ValueError("WebEngine source notice inventory changed")
    expected = {"inventory.json"}
    for root in (source, target):
        if any(path.is_symlink() for path in root.rglob("*")):
            raise ValueError("WebEngine source notice link is not allowed")
    rust_paths = rust.verify_rust_summary(record.get("rust_source_notices"), source)
    members = {
        notice_path(name): f"{ROOT}/{name}"
        for name in (*SOURCE_FILES, *OPTIONAL_SOURCE_FILES, *rust_paths)
    }
    allowed = set(members)
    allowed.update(
        f"credits/{path}"
        for path in (
            "verified-inputs.json",
            "chromium-credits.html",
        )
    )
    for item in record["files"]:
        if not isinstance(item, dict):
            raise ValueError("Invalid WebEngine source notice record")
        relative = source_path(item.get("notice_path"))
        path = PurePosixPath(relative)
        copied = PurePosixPath(*path.parts[1:]).as_posix()
        if (
            path.parts[0] != "webengine-source"
            or copied not in allowed
            or copied in expected
        ):
            raise ValueError("Invalid WebEngine source notice output path")
        archive_member = members.get(copied)
        if (
            item.get("archive_member") != archive_member
            or (source / copied).stat().st_size != item.get("bytes")
            or not 0 < (source / copied).stat().st_size <= _FILE_LIMIT
            or file_hash(source / copied) != item.get("sha256")
        ):
            raise ValueError("WebEngine source notice file changed")
        expected.add(copied)
    if not {notice_path(path) for path in (*SOURCE_FILES, *rust_paths)} <= expected:
        raise ValueError("WebEngine source notice files are missing")
    for root in (source, target):
        entries = list(root.rglob("*"))
        if {
            path.relative_to(root).as_posix() for path in entries if path.is_file()
        } != expected:
            raise ValueError("WebEngine source notice file set differs in bundle")
    for relative in expected:
        if (source / relative).read_bytes() != (target / relative).read_bytes():
            raise ValueError(f"Bundled WebEngine source notice differs: {relative}")
