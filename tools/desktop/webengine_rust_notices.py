"""Retain conservative Rust source notices without inferring binary inclusion."""

import re
from pathlib import Path, PurePosixPath

from tools.desktop.webengine_source_credits import (
    bounded_bytes,
    notice_path,
    source_path,
)

RUST_ROOT = "src/3rdparty/chromium/third_party/rust/"
FILE_LIMIT = 2 * 1024 * 1024
MEMBER_LIMIT = 1024
PAYLOAD_LIMIT = 16 * 1024 * 1024
_CHROMIUM = "src/3rdparty/chromium/"
_NOTICE = re.compile(r"(?:licen[cs]e|copying|notice)(?:$|[._-].+)", re.IGNORECASE)


def is_rust_notice(relative: str) -> bool:
    if not relative.startswith(RUST_ROOT):
        return False
    name = PurePosixPath(relative).name
    if name != "README.chromium" and not _NOTICE.fullmatch(name):
        return False
    source_path(relative)
    return True


def _references(relative: str, payload: bytes) -> tuple[str, ...]:
    lines = re.findall(
        r"^License File:[ \t]*(.+)$", payload.decode("utf-8"), re.MULTILINE
    )
    if len(lines) != 1:
        raise ValueError(f"Rust source metadata requires one license field: {relative}")
    references = []
    for value in lines[0].split(","):
        value = value.strip()
        path = (
            _CHROMIUM + source_path(value[2:])
            if value.startswith("//")
            else (PurePosixPath(relative).parent / source_path(value)).as_posix()
        )
        if not is_rust_notice(path) or PurePosixPath(path).name == "README.chromium":
            raise ValueError(
                f"Rust source license reference leaves notice scope: {path}"
            )
        references.append(path)
    if len(references) != len(set(references)):
        raise ValueError(f"Duplicate Rust source license reference: {relative}")
    return tuple(references)


def rust_summary(payloads: dict[str, bytes]) -> dict[str, object]:
    """Validate raw metadata references and describe the conservative file set."""
    if (
        len(payloads) > MEMBER_LIMIT
        or sum(map(len, payloads.values())) > PAYLOAD_LIMIT
        or any(
            not is_rust_notice(path) or not 0 < len(data) <= FILE_LIMIT
            for path, data in payloads.items()
        )
    ):
        raise ValueError("Rust source notices exceed scope or collection limits")
    metadata = [path for path in payloads if path.endswith("/README.chromium")]
    if payloads and not metadata:
        raise ValueError("Rust source notices have no crate metadata")
    references = {
        reference
        for path in metadata
        for reference in _references(path, payloads[path])
    }
    missing = references - payloads.keys()
    if missing:
        raise ValueError(f"Rust source license members are missing: {sorted(missing)}")
    return {
        "status": "collected_conservative" if payloads else "absent_in_archive",
        "scope": "conservative_rust_source_tree_not_vendor_gn",
        "binary_inclusion": "not_verified",
        "metadata_files": len(metadata),
        "license_notice_files": len(payloads) - len(metadata),
        "referenced_license_files": len(references),
        "bytes": sum(map(len, payloads.values())),
        "members": sorted(payloads),
    }


def verify_rust_summary(record: object, source: Path) -> set[str]:
    """Check supplemental paths and raw metadata against a packaged inventory."""
    if record is None:
        return set()
    if not isinstance(record, dict) or not isinstance(record.get("members"), list):
        raise ValueError("Invalid Rust source notice inventory")
    members = record["members"]
    if len(members) > MEMBER_LIMIT:
        raise ValueError("Rust source notice inventory exceeds member limit")
    payloads = {}
    total = 0
    for relative in members:
        relative = source_path(relative)
        if not is_rust_notice(relative) or relative in payloads:
            raise ValueError("Invalid or duplicate Rust source notice inventory path")
        path = source / notice_path(relative)
        if not path.exists() or path.is_symlink():
            raise ValueError(f"Rust source notice member is missing: {relative}")
        payload = bounded_bytes(path, FILE_LIMIT)
        total += len(payload)
        if total > PAYLOAD_LIMIT:
            raise ValueError("Rust source notice inventory exceeds payload limit")
        payloads[relative] = payload
    expected = rust_summary(payloads)
    if record != expected or any(
        type(record[key]) is not type(value) for key, value in expected.items()
    ):
        raise ValueError("Rust source notice inventory differs from raw metadata")
    return set(payloads)
