"""Check paths and file sizes in a wheel or source archive."""

import argparse
import json
import tarfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any


def _safe_name(name: str, seen: set[str]) -> None:
    path = PurePosixPath(name)
    if not name or path.is_absolute() or ".." in path.parts or name in seen:
        raise ValueError(f"invalid or duplicate archive member: {name}")
    seen.add(name)


def inventory(archive: Path, kind: str) -> dict[str, Any]:
    """Inspect bytes in the archive, not files currently in the checkout."""
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    if kind == "wheel":
        with zipfile.ZipFile(archive) as wheel:
            for member in wheel.infolist():
                _safe_name(member.filename, seen)
                entry: dict[str, Any] = {
                    "path": member.filename,
                    "kind": "directory" if member.is_dir() else "file",
                    "size": member.file_size,
                }
                if not member.is_dir() and len(wheel.read(member)) != member.file_size:
                    raise ValueError(f"invalid member size: {member.filename}")
                entries.append(entry)
    elif kind == "sdist":
        with tarfile.open(archive, "r:gz") as source:
            for item in source:
                _safe_name(item.name, seen)
                entry = {"path": item.name, "kind": "directory", "size": 0}
                if item.isfile():
                    stream = source.extractfile(item)
                    if stream is None:
                        raise ValueError(f"cannot read archive member: {item.name}")
                    with stream:
                        if len(stream.read()) != item.size:
                            raise ValueError(f"invalid member size: {item.name}")
                    entry.update(kind="file", size=item.size)
                elif not item.isdir():
                    raise ValueError(f"unexpected archive member type: {item.name}")
                entries.append(entry)
    else:
        raise ValueError(f"unsupported distribution kind: {kind}")
    return {
        "archive": archive.name,
        "archive_bytes": archive.stat().st_size,
        "kind": kind,
        "member_count": len(entries),
        "file_count": sum(item["kind"] == "file" for item in entries),
        "members": sorted(entries, key=lambda item: item["path"]),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--kind", choices=("wheel", "sdist"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--require", action="append", default=[])
    arguments = parser.parse_args()
    output = arguments.output.resolve()
    if output.exists():
        parser.error("inventory output already exists")
    result = inventory(arguments.archive.resolve(strict=True), arguments.kind)
    members = {item["path"] for item in result["members"]}
    for required in arguments.require:
        if not any(name.endswith(required) for name in members):
            parser.error(f"required archive item is missing: {required}")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", "utf-8")
    print(
        json.dumps(
            {key: value for key, value in result.items() if key != "members"},
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
