"""Resolve native-library ownership from exact local Conda package records."""

import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from tools.desktop.conda_notice_files import (
    INSTALLED_RECORD_LIMIT,
    digest,
    read_object,
)
from tools.desktop.conda_notice_files import (
    copy_package_notices as copy_package_notices,
)

_COMPONENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+!-]{0,199}\Z")
_PACKAGE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.+!-]{0,199}\Z")


@dataclass(frozen=True)
class CondaPackage:
    name: str
    version: str
    build: str
    subdir: str
    declared_license: str | None
    record_path: str
    record_sha256: str
    cache_path: str | None

    @property
    def identity(self) -> str:
        return f"{self.name}-{self.version}-{self.build}"


@dataclass(frozen=True)
class Ownership:
    status: str
    package: CondaPackage | None = None
    candidates: tuple[str, ...] = ()
    detail: str | None = None
    candidate_packages: tuple[CondaPackage, ...] = ()


def _component(record: dict[str, object], name: str) -> str:
    value = record.get(name)
    pattern = _PACKAGE_NAME if name == "name" else _COMPONENT
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError(f"Invalid Conda package {name}")
    return value


def _relative(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Conda file entries must be relative paths")
    path = PurePosixPath(value)
    if (
        not value
        or len(value) > 4096
        or path.is_absolute()
        or path.as_posix() != value
        or path == PurePosixPath(".")
        or ".." in path.parts
        or "\\" in value
        or any(ord(character) < 32 for character in value)
    ):
        raise ValueError("Conda file entries must be canonical relative paths")
    return value


def _cache(record: dict[str, object]) -> str | None:
    link = record.get("link")
    if link is not None and not isinstance(link, dict):
        raise ValueError("Invalid Conda package cache link")
    candidates = [record.get("extracted_package_dir")]
    if isinstance(link, dict):
        candidates.append(link.get("source"))
    paths = set()
    for value in candidates:
        if value is None:
            continue
        if not isinstance(value, str) or not Path(value).is_absolute():
            raise ValueError("Conda cache paths must be absolute")
        if str(Path(value)) != value or ".." in Path(value).parts:
            raise ValueError("Conda cache paths must be canonical")
        paths.add(value)
    if len(paths) > 1:
        raise ValueError("Conda package cache locations disagree")
    return next(iter(paths), None)


class CondaIndex:
    def __init__(self, prefix: Path):
        if not prefix.is_absolute():
            raise ValueError("Conda prefix must be absolute")
        self.prefix = prefix.resolve(strict=True)
        directory = self.prefix / "conda-meta"
        self._available = directory.is_dir()
        self._owners: dict[Path, set[CondaPackage]] = {}
        if not self._available:
            return
        if directory.resolve() != directory:
            raise ValueError("Conda metadata must be a canonical directory")
        records = sorted(directory.glob("*.json"))
        if len(records) > 10_000:
            raise ValueError("Conda index exceeds its package limit")
        for path in records:
            if path.resolve(strict=True) != path:
                raise ValueError("Conda package record must be canonical")
            record, payload = read_object(path, INSTALLED_RECORD_LIMIT)
            license_name = record.get("license")
            if license_name is not None and not isinstance(license_name, str):
                raise ValueError("Invalid Conda declared license")
            package = CondaPackage(
                _component(record, "name"),
                _component(record, "version"),
                _component(record, "build"),
                _component(record, "subdir"),
                license_name,
                str(path),
                digest(payload),
                _cache(record),
            )
            if path.name != package.identity + ".json":
                raise ValueError(
                    "Conda installed record filename disagrees with identity"
                )
            files = record.get("files")
            if not isinstance(files, list) or len(files) > 200_000:
                raise ValueError("Invalid or oversized Conda file list")
            for value in files:
                source = self.prefix / _relative(value)
                self._owners.setdefault(source, set()).add(package)
                if source.is_symlink():
                    try:
                        resolved = source.resolve(strict=True)
                    except (FileNotFoundError, RuntimeError):
                        continue
                    if resolved.is_relative_to(self.prefix):
                        self._owners.setdefault(resolved, set()).add(package)

    def owner(self, source: Path) -> Ownership:
        if not source.is_absolute() or ".." in source.parts:
            raise ValueError("Conda ownership requires an exact absolute path")
        resolved = source.resolve(strict=True)
        if not source.is_relative_to(self.prefix) or not resolved.is_relative_to(
            self.prefix
        ):
            raise ValueError("Conda library must stay inside its interpreter prefix")
        if not source.is_file():
            raise ValueError("Conda library must be a regular file")
        if not self._available:
            return Ownership(
                "lookup_unavailable", detail="No local conda-meta directory"
            )
        owners = self._owners.get(source, set()) | self._owners.get(resolved, set())
        candidates = tuple(sorted(package.identity for package in owners))
        if not owners:
            return Ownership("unmatched")
        if len(owners) != 1:
            return Ownership(
                "ambiguous",
                candidates=candidates,
                candidate_packages=tuple(
                    sorted(owners, key=lambda package: package.identity)
                ),
            )
        return Ownership("matched", next(iter(owners)), candidates)
