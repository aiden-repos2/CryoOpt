"""Exact input, dependency-notice and bundle-file inventories."""

import hashlib
import importlib.metadata as metadata
import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from tools.desktop.supplemental_notices import collect_supplemental_notices


def file_hash(path: Path) -> str:
    with path.open("rb") as stream:
        return "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path: Path, payload: object) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, indent=2, sort_keys=True)
        stream.write("\n")


def source_inventory(root: Path, extra: tuple[str, ...] = ()) -> dict[str, bytes]:
    paths = [root / name for name in ("LICENSE", "README.md", "pyproject.toml")]
    for directory in (root / "src", root / "tools/desktop"):
        paths.extend(
            path
            for path in directory.rglob("*")
            if path.is_file() and "__pycache__" not in path.parts
        )
    paths.append(root / "tools/__init__.py")
    paths.extend(root / name for name in extra)
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(set(paths))
    }


def snapshot_source(
    root: Path, destination: Path, extra: tuple[str, ...] = ()
) -> dict[str, int]:
    # Read the files again after copying to catch edits during the build.
    before = source_inventory(root, extra)
    for relative in before:
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / relative, target)
    copied = source_inventory(destination, extra)
    if before != copied or before != source_inventory(root, extra):
        raise RuntimeError("source changed while snapshotting; use a fresh output")
    return {name: len(data) for name, data in copied.items()}


def source_revision(root: Path) -> dict[str, object]:
    try:
        revision = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True
        )
    except FileNotFoundError:
        return {"revision": None, "dirty": None}
    if revision.returncode:
        return {"revision": None, "dirty": None}
    changes = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    return {"revision": revision.stdout.strip(), "dirty": bool(changes.stdout)}


def runtime_distributions() -> tuple[metadata.Distribution, ...]:
    pending = ["cryoopt", "PySide6", "plotly", "reportlab"]
    found: dict[str, metadata.Distribution] = {}
    while pending:
        name = canonicalize_name(pending.pop())
        if name in found:
            continue
        distribution = metadata.distribution(name)
        found[name] = distribution
        for text in distribution.requires or ():
            requirement = Requirement(text)
            if requirement.marker is None or requirement.marker.evaluate({"extra": ""}):
                pending.append(requirement.name)
    return tuple(found[key] for key in sorted(found))


def dependency_notices(
    destination: Path,
    supplemental_source: Path,
    *,
    cryoopt_license: Path | None = None,
) -> tuple[str, ...]:
    runtime = runtime_distributions()
    source_license: tuple[bytes, str] | None = None
    if any(canonicalize_name(item.metadata["Name"]) == "cryoopt" for item in runtime):
        if cryoopt_license is None or not cryoopt_license.is_file():
            raise ValueError("Archived CryoOpt source LICENSE is missing")
        payload = cryoopt_license.read_bytes()
        if not payload:
            raise ValueError("Archived CryoOpt source LICENSE is empty")
        source_license = (
            payload,
            "sha256:" + hashlib.sha256(payload).hexdigest(),
        )
    destination.mkdir()
    records: list[dict[str, object]] = []
    for distribution in runtime:
        name = canonicalize_name(distribution.metadata["Name"])
        directory = destination / name
        directory.mkdir()
        texts: dict[str, str] = {}
        for item in distribution.files or ():
            if item.suffix.lower() in {".py", ".pyc", ".pyo", ".pyi"}:
                continue
            if not any(
                word in item.name.lower() for word in ("license", "copying", "notice")
            ):
                continue
            source = Path(str(distribution.locate_file(item)))
            if not source.is_file():
                continue
            digest = file_hash(source)
            target = directory / (digest[7:19] + "-" + item.name)
            if not target.exists():
                shutil.copyfile(source, target)
            texts[target.relative_to(destination).as_posix()] = digest
        source_record = None
        if name == "cryoopt" and source_license is not None:
            payload, digest = source_license
            target = directory / (digest[7:19] + "-LICENSE")
            if target.exists() and file_hash(target) != digest:
                raise ValueError("CryoOpt source LICENSE destination differs")
            if not target.exists():
                target.write_bytes(payload)
            notice_path = target.relative_to(destination).as_posix()
            texts[notice_path] = digest
            source_record = {
                "source_path": "LICENSE",
                "notice_path": notice_path,
                "sha256": digest,
                "bytes": len(payload),
            }
        record: dict[str, object] = {
            "name": name,
            "version": distribution.version,
            "declared_license": distribution.metadata.get("License-Expression")
            or distribution.metadata.get("License"),
            "project_urls": distribution.metadata.get_all("Project-URL") or [],
            "license_files": texts,
            "license_text_missing": not texts,
        }
        if source_record is not None:
            record["source_license"] = source_record
        if name in {"pyside6", "pyside6-addons", "pyside6-essentials", "shiboken6"}:
            record["official_license_references"] = [
                "https://doc.qt.io/qtforpython-6/licenses.html",
                "https://doc.qt.io/qt-6/qtwebengine-licensing.html",
                "https://code.qt.io/cgit/pyside/pyside-setup.git/",
                "https://code.qt.io/cgit/qt/qtwebengine.git/",
            ]
            record["supplemental_notices"] = collect_supplemental_notices(
                name, distribution.version, supplemental_source, directory
            )
        elif name == "plotly":
            record["supplemental_notices"] = collect_supplemental_notices(
                name, distribution.version, supplemental_source / "plotly", directory
            )
        records.append(record)
        write_json(directory / "package-notice.json", record)
    write_json(destination / "inventory.json", records)
    return tuple(canonicalize_name(item.metadata["Name"]) for item in runtime)


def environment_inventory() -> dict[str, object]:
    names = {
        canonicalize_name(item.metadata["Name"]) for item in metadata.distributions()
    }
    return {
        "python": sys.version,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "mac_version": platform.mac_ver()[0],
        "libc": platform.libc_ver(),
        "packages": {
            name: metadata.distribution(name).version for name in sorted(names)
        },
    }


def bundle_inventory(bundle: Path) -> dict[str, object]:
    files: dict[str, object] = {}
    byte_size = 0
    for path in sorted(bundle.rglob("*")):
        relative = path.relative_to(bundle).as_posix()
        if path.is_symlink():
            if not path.resolve().is_relative_to(bundle.resolve()):
                raise ValueError(f"bundle link escapes the bundle: {relative}")
            files[relative] = {"symlink": str(path.readlink())}
        elif path.is_file():
            size = path.stat().st_size
            byte_size += size
            files[relative] = {"sha256": file_hash(path), "bytes": size}
    return {"files": files, "bytes": byte_size}
