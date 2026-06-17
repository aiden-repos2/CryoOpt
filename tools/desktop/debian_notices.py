"""Resolve exact local Debian package ownership and copy its notice texts."""

import hashlib
import re
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

DOC_ROOT = Path("/usr/share/doc")
COMMON_ROOT = Path("/usr/share/common-licenses")
_PACKAGE = re.compile(r"[a-z0-9][a-z0-9+.-]*(?::[a-z0-9][a-z0-9-]*)?\Z")
_COMMON_REFERENCE = re.compile(r"/usr/share/common-licenses/([A-Za-z0-9.+_/-]+)")


@dataclass(frozen=True)
class DebianPackage:
    name: str
    version: str
    architecture: str


@dataclass(frozen=True)
class Ownership:
    status: str
    package: DebianPackage | None = None
    candidates: tuple[str, ...] = ()
    detail: str | None = None


def package_owner(source: Path) -> Ownership:
    candidates: set[str] = set()
    for path in dict.fromkeys((source, source.resolve())):
        if not path.is_absolute() or any(token in str(path) for token in "*?[]\n\r"):
            raise ValueError("Package lookup requires an exact absolute source path")
        try:
            result = subprocess.run(
                ["dpkg-query", "--search", str(path)],
                capture_output=True,
                text=True,
                check=False,
            )
        except FileNotFoundError:
            return Ownership("lookup_unavailable", detail="dpkg-query is not installed")
        if result.returncode == 1:
            continue
        if result.returncode:
            return Ownership("lookup_failed", detail=result.stderr.strip())
        for line in result.stdout.splitlines():
            owners, separator, owned_path = line.rpartition(": ")
            if separator and owned_path == str(path):
                for owner in owners.split(", "):
                    if not _PACKAGE.fullmatch(owner):
                        return Ownership(
                            "lookup_failed", detail="Invalid package owner"
                        )
                    candidates.add(owner)
    if not candidates:
        return Ownership("unmatched")
    if len(candidates) != 1:
        return Ownership("ambiguous", candidates=tuple(sorted(candidates)))
    owner = next(iter(candidates))
    result = subprocess.run(
        [
            "dpkg-query",
            "--show",
            "--showformat=${binary:Package}\t${Version}\t${Architecture}\n",
            owner,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    fields = result.stdout.strip().split("\t")
    if result.returncode or len(fields) != 3 or not all(fields):
        return Ownership(
            "lookup_failed", candidates=(owner,), detail="Missing package identity"
        )
    name, version, architecture = fields
    if (
        not _PACKAGE.fullmatch(name)
        or name.split(":")[0] != owner.split(":")[0]
        or (":" in name and name.split(":")[1] != architecture)
        or (":" in owner and owner.split(":")[1] != architecture)
    ):
        return Ownership(
            "lookup_failed", candidates=(owner,), detail="Package identity mismatch"
        )
    return Ownership("matched", DebianPackage(name, version, architecture), (owner,))


def _read_notice(path: Path, root: Path) -> bytes | None:
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("Notice link escapes its local notice directory")
    try:
        with path.open("rb") as stream:
            payload = stream.read(2 * 1024 * 1024 + 1)
    except FileNotFoundError:
        return None
    if len(payload) > 2 * 1024 * 1024:
        raise ValueError("Native notice exceeds the supported text size")
    return payload


def copy_package_notices(
    package: DebianPackage, destination: Path
) -> dict[str, object]:
    if not _PACKAGE.fullmatch(package.name):
        raise ValueError("Unsafe package notice directory")
    copyright_path = DOC_ROOT / package.name.split(":")[0] / "copyright"
    payload = _read_notice(copyright_path, DOC_ROOT)
    record: dict[str, object] = {**asdict(package), "files": {}, "missing": []}
    if payload is None:
        record.update(status="copyright_missing", missing=[str(copyright_path)])
        return record
    planned = {"copyright": (copyright_path, payload)}
    missing = []
    text = payload.decode("utf-8", errors="replace")
    for name in sorted(set(_COMMON_REFERENCE.findall(text))):
        name = name.rstrip(".")
        if not name or name in {".", ".."} or "/" in name:
            raise ValueError("Unsafe common-license reference")
        source = COMMON_ROOT / name
        license_payload = _read_notice(source, COMMON_ROOT)
        if license_payload is None:
            missing.append(str(source))
        else:
            planned[f"common-licenses/{name}"] = (source, license_payload)
    destination.mkdir(parents=True, exist_ok=False)
    files = {}
    for relative, (source, data) in planned.items():
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(data)
        files[relative] = {
            "source_path": str(source),
            "resolved_source_path": str(source.resolve()),
            "sha256": "sha256:" + hashlib.sha256(data).hexdigest(),
        }
    record.update(
        status="partial" if missing else "collected", files=files, missing=missing
    )
    return record
