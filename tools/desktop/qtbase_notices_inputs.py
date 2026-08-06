"""Bounded, confined source inputs for the QtBase notice supplement."""

from __future__ import annotations

import errno
import hashlib
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

METADATA_LIMIT = 1024 * 1024
TEXT_LIMIT = 2 * 1024 * 1024
TOTAL_LIMIT = 32 * 1024 * 1024
FILE_LIMIT = 4096
SCAN_LIMIT = 200_000


def confined(path: Path, root: Path) -> tuple[Path, Path]:
    try:
        resolved = path.resolve()
        lexical = Path(os.path.abspath(path))
        normalized = lexical.resolve()
    except RuntimeError as exc:
        raise ValueError("QtBase notice source contains a link cycle") from exc
    if not lexical.is_relative_to(root) or not resolved.is_relative_to(root):
        raise ValueError("QtBase notice reference escapes the source tree")
    if normalized != resolved:
        raise ValueError("QtBase notice parent traversal changes its symlink target")
    return lexical, resolved


def reference_path(directory: Path, value: str, root: Path) -> Path:
    if (
        not value
        or PurePosixPath(value).is_absolute()
        or any(ord(character) < 32 for character in value)
        or "\\" in value
        or ":" in value
    ):
        raise ValueError("QtBase notice references must be relative file paths")
    return confined(directory / value, root)[0]


def read_bytes(path: Path, limit: int) -> bytes:
    try:
        if not stat.S_ISREG(path.stat().st_mode):
            raise ValueError("QtBase notice input must be a regular file")
        with path.open("rb") as stream:
            payload = stream.read(limit + 1)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ValueError("QtBase notice source contains a link cycle") from exc
        raise
    if len(payload) > limit:
        raise ValueError("QtBase notice input exceeds its byte limit")
    return payload


def metadata_paths(root: Path) -> list[Path]:
    result: list[Path] = []
    visited = 0

    def failed(error: OSError) -> None:
        raise error

    for directory, directories, files in os.walk(root, onerror=failed):
        visited += len(directories) + len(files)
        if visited > SCAN_LIMIT:
            raise ValueError("QtBase source scan exceeds its entry limit")
        # Do not follow directory aliases; reject aliases that leave the source.
        for name in directories:
            confined(Path(directory) / name, root)
        if "qt_attribution.json" in files:
            result.append(Path(directory) / "qt_attribution.json")
        if len(result) > FILE_LIMIT:
            raise ValueError("QtBase attribution count exceeds its limit")
    return sorted(result)


@dataclass
class NoticeInput:
    source: Path
    resolved: Path
    payload: bytes
    limit: int
    kinds: set[str] = field(default_factory=set)


class QtBaseInputs:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.items: dict[str, NoticeInput] = {}
        self.total = 0

    def add(self, path: Path, kind: str, limit: int = TEXT_LIMIT) -> str | None:
        source, resolved = confined(path, self.root)
        relative = source.relative_to(self.root).as_posix()
        if relative in self.items:
            item = self.items[relative]
            if len(item.payload) > limit:
                raise ValueError("QtBase notice input exceeds its byte limit")
            item.limit = min(item.limit, limit)
            item.kinds.add(kind)
            return relative
        try:
            payload = read_bytes(source, limit)
        except FileNotFoundError:
            return None
        if len(self.items) >= FILE_LIMIT or self.total + len(payload) > TOTAL_LIMIT:
            raise ValueError("QtBase notice set exceeds its size limit")
        self.items[relative] = NoticeInput(source, resolved, payload, limit, {kind})
        self.total += len(payload)
        return relative

    def verify(self) -> None:
        for item in self.items.values():
            _, resolved = confined(item.source, self.root)
            if (
                resolved != item.resolved
                or read_bytes(item.source, item.limit) != item.payload
            ):
                raise ValueError("QtBase notice input changed during collection")

    def copy(self, destination: Path) -> dict[str, object]:
        files: dict[str, object] = {}
        for relative, item in sorted(self.items.items()):
            copied = "source/" + relative
            target = destination / copied
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(item.payload)
            files[copied] = {
                "source_relative_path": relative,
                "source_path": str(item.source),
                "resolved_source_path": str(item.resolved),
                "sha256": "sha256:" + hashlib.sha256(item.payload).hexdigest(),
                "bytes": len(item.payload),
                "kinds": sorted(item.kinds),
            }
        return files
