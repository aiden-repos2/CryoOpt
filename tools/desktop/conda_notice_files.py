"""Copy bounded local Conda license and recipe payloads without executing them."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from tools.desktop.conda_notices import CondaPackage

INSTALLED_RECORD_LIMIT = 32 * 1024 * 1024
_FILE_LIMIT = 2 * 1024 * 1024
_TOTAL_LIMIT = 32 * 1024 * 1024


def digest(payload: bytes) -> str:
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate Conda metadata key")
        result[key] = value
    return result


def _read(path: Path, limit: int) -> bytes:
    if not path.is_file():
        raise FileNotFoundError(path)
    with path.open("rb") as stream:
        payload = stream.read(limit + 1)
    if len(payload) > limit:
        raise ValueError("Conda notice input exceeds its byte limit")
    return payload


def read_object(path: Path, limit: int) -> tuple[dict[str, object], bytes]:
    payload = _read(path, limit)
    record = json.loads(payload.decode("utf-8"), object_pairs_hook=_unique)
    if not isinstance(record, dict):
        raise ValueError("Conda metadata must be a JSON object")
    return cast(dict[str, object], record), payload


def copy_package_notices(package: CondaPackage, destination: Path) -> dict[str, object]:
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"Conda notice destination already exists: {destination}")
    installed = Path(package.record_path)
    if installed.resolve(strict=True) != installed:
        raise ValueError("Conda installed record changed to a symbolic link")
    _, installed_payload = read_object(installed, INSTALLED_RECORD_LIMIT)
    if digest(installed_payload) != package.record_sha256:
        raise ValueError("Conda installed record changed after ownership lookup")
    if destination.resolve().is_relative_to(installed.parent.parent):
        raise ValueError("Conda notice output must not modify the interpreter prefix")
    record: dict[str, object] = {**asdict(package), "identity": package.identity}
    planned: dict[str, tuple[Path, bytes, str]] = {
        "installed-record.json": (installed, installed_payload, "installed_metadata")
    }
    missing: list[str] = []
    cache = Path(package.cache_path) if package.cache_path else None
    if cache is None or not cache.exists():
        missing.append("cache")
    else:
        if cache.resolve(strict=True) != cache or not cache.is_dir():
            raise ValueError("Conda cache must be a canonical directory")
        if destination.resolve().is_relative_to(cache):
            raise ValueError("Conda notice output must not modify its cache")
        info = cache / "info"
        index = info / "index.json"
        if not index.exists():
            missing.append("info/index.json")
        else:
            if info.resolve(strict=True) != info or index.resolve(strict=True) != index:
                raise ValueError("Conda cache metadata must be canonical")
            cached, payload = read_object(index, _FILE_LIMIT)
            if any(
                cached.get(key) != getattr(package, key)
                for key in ("name", "version", "build", "subdir")
            ):
                raise ValueError(
                    "Conda cache identity disagrees with installed package"
                )
            if cached.get("license") != package.declared_license:
                raise ValueError(
                    "Conda cache declared license disagrees with installation"
                )
            planned["info/index.json"] = (index, payload, "cache_metadata")

            def collect(path: Path, kind: str) -> None:
                resolved = path.resolve(strict=True)
                if not resolved.is_relative_to(info) or path.is_symlink():
                    raise ValueError(
                        "Conda notice links must not redirect cached inputs"
                    )
                if path.is_dir():
                    for child in sorted(path.iterdir()):
                        collect(child, kind)
                    return
                if not path.is_file():
                    raise ValueError("Unsupported Conda notice filesystem entry")
                relative = path.relative_to(cache).as_posix()
                data = _read(path, _FILE_LIMIT)
                if kind != "recipe" and not data.strip():
                    missing.append(relative + ":empty")
                planned[relative] = (path, data, kind)
                if (
                    len(planned) > 1024
                    or sum(len(item[1]) for item in planned.values()) > _TOTAL_LIMIT
                ):
                    raise ValueError("Conda notice set exceeds its size limit")

            for name, kind in (("licenses", "license"), ("recipe", "recipe")):
                directory = info / name
                if directory.exists() or directory.is_symlink():
                    collect(directory, kind)
                if not any(
                    item[2] == kind and (kind == "recipe" or item[1].strip())
                    for item in planned.values()
                ):
                    missing.append(f"info/{name}")
            for name in ("about.json", "hash_input.json"):
                path = info / name
                if path.exists() or path.is_symlink():
                    collect(path, "source_metadata")
    for path, payload, _ in planned.values():
        limit = INSTALLED_RECORD_LIMIT if path == installed else _FILE_LIMIT
        if path.resolve(strict=True) != path or _read(path, limit) != payload:
            raise ValueError("Conda notice input changed during collection")
    files: dict[str, object] = {}
    destination.mkdir(parents=True, exist_ok=False)
    for relative, (source, payload, kind) in planned.items():
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(payload)
        files[relative] = {
            "source_path": str(source),
            "resolved_source_path": str(source.resolve()),
            "sha256": digest(payload),
            "bytes": len(payload),
            "kind": kind,
        }
    record.update(
        status="partial" if missing else "collected", files=files, missing=missing
    )
    return record
