"""Copy version-matched upstream notices from the recorded source snapshot."""

import hashlib
import json
from pathlib import Path
from typing import TypedDict, cast


class NoticeFile(TypedDict):
    path: str
    sha256: str
    url: str


class NoticeSet(TypedDict):
    packages: list[str]
    version: str
    repository: str
    revision: str
    scope: str
    remaining: list[str]
    files: list[NoticeFile]


def collect_supplemental_notices(
    package: str, version: str, source: Path, destination: Path
) -> dict[str, object] | None:
    manifest = cast(
        NoticeSet, json.loads((source / "manifest.json").read_text(encoding="utf-8"))
    )
    if package not in manifest["packages"]:
        return None
    if version != manifest["version"]:
        return {
            "status": "version_not_collected",
            "available_version": manifest["version"],
            "files": {},
        }
    planned: list[tuple[bytes, NoticeFile]] = []
    for item in manifest["files"]:
        relative = Path(item["path"])
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("supplemental notice path must stay relative")
        path = source / relative
        if not path.resolve().is_relative_to(source.resolve()):
            raise ValueError("supplemental notice escapes its source snapshot")
        payload = path.read_bytes()
        digest = "sha256:" + hashlib.sha256(payload).hexdigest()
        if digest != item["sha256"]:
            raise ValueError(f"supplemental notice hash mismatch: {item['path']}")
        planned.append((payload, item))
    target = destination / "upstream"
    target.mkdir()
    copied: dict[str, object] = {}
    for payload, item in planned:
        output = target / item["path"]
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("xb") as stream:
            stream.write(payload)
        copied[output.relative_to(destination.parent).as_posix()] = {
            "sha256": item["sha256"],
            "url": item["url"],
        }
    return {
        "status": "partial",
        "version": version,
        "repository": manifest["repository"],
        "revision": manifest["revision"],
        "scope": manifest["scope"],
        "remaining": manifest["remaining"],
        "files": copied,
    }
