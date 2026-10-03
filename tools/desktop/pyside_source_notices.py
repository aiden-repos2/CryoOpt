"""Copy selected PySide source texts without claiming binary-source lineage."""

import hashlib
import json
import stat
import tarfile
from pathlib import Path, PurePosixPath

from tools.desktop.build_inventory import file_hash, write_json

VERSION = "6.11.2"
ARCHIVE_NAME = f"pyside-setup-everywhere-src-{VERSION}.tar.xz"
ARCHIVE_SHA256 = (
    "sha256:cba47efbaad1bedd529725cbc14e21f156c7a19366f07b3edfbb076ffd7afdf8"
)
ARCHIVE_URL = (
    "https://download.qt.io/official_releases/QtForPython/pyside6/"
    f"PySide6-{VERSION}-src/{ARCHIVE_NAME}"
)
PACKAGES = ("pyside6", "pyside6-addons", "pyside6-essentials", "shiboken6")
SOURCE_FILES = (
    "LICENSES/Apache-2.0.txt",
    "LICENSES/BSD-3-Clause.txt",
    "LICENSES/GPL-2.0-only.txt",
    "sources/pyside6/COPYING",
    "sources/shiboken6/COPYING",
    "sources/shiboken6/COPYING.libshiboken",
)
_ROOT = f"pyside-setup-everywhere-src-{VERSION}"
_ARCHIVE_LIMIT = 64 * 1024 * 1024
_FILE_LIMIT = 2 * 1024 * 1024


def _member_bytes(archive: tarfile.TarFile, relative: str) -> bytes:
    name = f"{_ROOT}/{relative}"
    members = [member for member in archive.getmembers() if member.name == name]
    if len(members) != 1 or not members[0].isfile():
        raise ValueError(f"PySide source member is missing or ambiguous: {relative}")
    member = members[0]
    if member.size <= 0 or member.size > _FILE_LIMIT:
        raise ValueError(f"PySide source member has invalid size: {relative}")
    stream = archive.extractfile(member)
    if stream is None:
        raise ValueError(f"PySide source member cannot be read: {relative}")
    with stream:
        payload = stream.read(_FILE_LIMIT + 1)
    if len(payload) != member.size:
        raise ValueError(f"PySide source member changed while reading: {relative}")
    return payload


def _wheel_versions(notices: Path) -> dict[str, str]:
    records = json.loads((notices / "inventory.json").read_text(encoding="utf-8"))
    if not isinstance(records, list):
        raise ValueError("PySide source requires a package notice inventory")
    versions: dict[str, str] = {}
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("Invalid package notice record")
        name, version = record.get("name"), record.get("version")
        if name in PACKAGES:
            if name in versions or not isinstance(version, str):
                raise ValueError("Duplicate or invalid PySide wheel identity")
            versions[name] = version
    if versions != dict.fromkeys(PACKAGES, VERSION):
        raise ValueError("PySide source version differs from installed wheels")
    return versions


def _snapshot_files(source: Path) -> tuple[str, tuple[tuple[str, str], ...]]:
    manifest_path = source / "manifest.json"
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes)
    if not isinstance(manifest, dict) or manifest.get("version") != VERSION:
        raise ValueError("PySide supplemental notice version differs from archive")
    files = manifest.get("files")
    if not isinstance(files, list) or len(files) != 7:
        raise ValueError("PySide supplemental notice file set changed")
    expected: list[tuple[str, str]] = []
    for item in files:
        if not isinstance(item, dict):
            raise ValueError("Invalid PySide supplemental notice record")
        relative, digest = item.get("path"), item.get("sha256")
        if not isinstance(relative, str) or not isinstance(digest, str):
            raise ValueError("Invalid PySide supplemental notice identity")
        path = PurePosixPath(relative)
        if path.is_absolute() or ".." in path.parts or relative in SOURCE_FILES:
            raise ValueError("Invalid PySide supplemental notice path")
        if not digest.startswith("sha256:") or len(digest) != 71:
            raise ValueError("Invalid PySide supplemental notice hash")
        local = source / relative
        if local.is_symlink() or file_hash(local) != digest:
            raise ValueError(f"PySide supplemental notice differs: {relative}")
        expected.append((relative, digest))
    if len({path for path, _ in expected}) != len(expected):
        raise ValueError("Duplicate PySide supplemental notice path")
    return "sha256:" + hashlib.sha256(manifest_bytes).hexdigest(), tuple(expected)


def collect_pyside_source_notices(
    archive_path: Path, supplemental_source: Path, notices: Path
) -> dict[str, object]:
    """Validate a pinned source archive, then copy selected texts into notices."""
    target = notices / "pyside-source"
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"PySide source notice destination exists: {target}")
    if (
        archive_path.name != ARCHIVE_NAME
        or archive_path.is_symlink()
        or not stat.S_ISREG(archive_path.stat().st_mode)
        or archive_path.stat().st_size > _ARCHIVE_LIMIT
        or file_hash(archive_path) != ARCHIVE_SHA256
    ):
        raise ValueError("PySide source archive identity differs from pinned 6.11.2")
    versions = _wheel_versions(notices)
    manifest_hash, supplemental = _snapshot_files(supplemental_source)
    payloads: dict[str, bytes] = {}
    with tarfile.open(archive_path, "r:xz") as archive:
        for relative, digest in supplemental:
            payload = _member_bytes(archive, relative)
            if "sha256:" + hashlib.sha256(payload).hexdigest() != digest:
                raise ValueError(f"PySide archive differs from supplement: {relative}")
            for package in PACKAGES:
                copied = notices / package / "upstream" / relative
                if copied.is_symlink() or file_hash(copied) != digest:
                    raise ValueError(
                        f"Copied PySide supplement differs from archive: {package}"
                    )
        for relative in SOURCE_FILES:
            payloads[relative] = _member_bytes(archive, relative)
    if file_hash(archive_path) != ARCHIVE_SHA256:
        raise ValueError("PySide source archive changed while collecting notices")
    target.mkdir()
    files: list[dict[str, object]] = []
    for relative, payload in payloads.items():
        copied = Path("source") / relative
        destination = target / copied
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as stream:
            stream.write(payload)
        files.append(
            {
                "archive_member": f"{_ROOT}/{relative}",
                "notice_path": (Path("pyside-source") / copied).as_posix(),
                "sha256": "sha256:" + hashlib.sha256(payload).hexdigest(),
                "bytes": len(payload),
            }
        )
    result: dict[str, object] = {
        "schema_version": 1,
        "status": "partial_source_notice_candidate",
        "binary_source_match": "not_verified",
        "archive": {
            "input_path": str(archive_path.resolve()),
            "version": VERSION,
            "sha256": ARCHIVE_SHA256,
            "official_source_url": ARCHIVE_URL,
        },
        "wheel_versions": versions,
        "supplemental_manifest_sha256": manifest_hash,
        "supplemental_members_verified": [path for path, _ in supplemental],
        "files": files,
        "limitations": [
            "Selected source texts are not a complete notice inventory.",
            "Archive version and bytes do not prove the installed wheels came from it.",
            "This record does not approve redistribution or prove legal compliance.",
        ],
    }
    write_json(target / "inventory.json", result)
    return result


def verify_bundled_pyside_notices(bundle: Path, notices: Path) -> None:
    """Check that a supplied source-text set survived packaging unchanged."""
    source = notices / "pyside-source"
    if not source.exists() and not source.is_symlink():
        return
    target = bundle / (
        "Contents/Resources/cryoopt-notices/pyside-source"
        if bundle.suffix == ".app"
        else "_internal/cryoopt-notices/pyside-source"
    )
    if (
        source.is_symlink()
        or not source.is_dir()
        or target.is_symlink()
        or not target.is_dir()
    ):
        raise ValueError("PySide source notices are missing from the bundle")
    record = json.loads((source / "inventory.json").read_text(encoding="utf-8"))
    if (
        not isinstance(record, dict)
        or record.get("status") != "partial_source_notice_candidate"
        or record.get("binary_source_match") != "not_verified"
        or not isinstance(record.get("archive"), dict)
        or record["archive"].get("sha256") != ARCHIVE_SHA256
        or record.get("wheel_versions") != dict.fromkeys(PACKAGES, VERSION)
        or not isinstance(record.get("files"), list)
        or len(record["files"]) != len(SOURCE_FILES)
    ):
        raise ValueError("PySide source notice inventory changed")
    expected = {"inventory.json"}
    allowed = {PurePosixPath(path).parts for path in SOURCE_FILES}
    for root in (source, target):
        entries = list(root.rglob("*"))
        if any(path.is_symlink() for path in entries):
            raise ValueError("PySide source notice link is not allowed")
    for item in record["files"]:
        if not isinstance(item, dict):
            raise ValueError("Invalid PySide source notice file record")
        copied, digest = item.get("notice_path"), item.get("sha256")
        if not isinstance(copied, str) or not isinstance(digest, str):
            raise ValueError("Invalid PySide source notice file identity")
        path = PurePosixPath(copied)
        if (
            path.parts[:2] != ("pyside-source", "source")
            or ".." in path.parts
            or path.parts[2:] not in allowed
            or item.get("archive_member") != f"{_ROOT}/{PurePosixPath(*path.parts[2:])}"
        ):
            raise ValueError("Invalid PySide source notice output path")
        relative = PurePosixPath(*path.parts[1:]).as_posix()
        if relative in expected or file_hash(source / relative) != digest:
            raise ValueError("PySide source notice file changed")
        expected.add(relative)
    for root in (source, target):
        entries = list(root.rglob("*"))
        present = {
            path.relative_to(root).as_posix() for path in entries if path.is_file()
        }
        if present != expected:
            raise ValueError("PySide source notice file set differs in bundle")
    for relative in expected:
        if (source / relative).read_bytes() != (target / relative).read_bytes():
            raise ValueError(f"Bundled PySide source notice differs: {relative}")
