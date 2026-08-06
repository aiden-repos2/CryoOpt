"""Decode Qt's source-attribution dialect without changing application JSON."""

from __future__ import annotations

import json
import math
import re
from typing import cast

ENTRY_LIMIT = 4096
_CRITICAL = {
    "Id",
    "Name",
    "License",
    "LicenseId",
    "LicenseFile",
    "LicenseFiles",
    "CopyrightFile",
    "Path",
    "Files",
}
_TEXT_FIELDS = {
    "Id",
    "Name",
    "License",
    "LicenseId",
    "LicenseFile",
    "CopyrightFile",
    "Path",
    "QDocModule",
    "QtUsage",
    "Description",
    "Homepage",
    "Version",
    "DownloadLocation",
    "PackageComment",
}
_TEXT_OR_LIST = {"Copyright", "Files", "PURL", "CPE"}


def module_version(payload: bytes) -> str:
    versions: list[str] = re.findall(
        r'^\s*set\(\s*QT_REPO_MODULE_VERSION\s+"([^"\r\n]+)"\s*\)\s*$',
        payload.decode("utf-8"),
        re.MULTILINE,
    )
    if len(versions) != 1 or not re.fullmatch(
        r"\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.-]+)?", versions[0]
    ):
        raise ValueError("QtBase source must declare one module version")
    return versions[0]


def _strings(value: object, *, nonempty: bool) -> bool:
    return (
        isinstance(value, list)
        and (bool(value) or not nonempty)
        and all(
            isinstance(item, str) and (bool(item.strip()) or not nonempty)
            for item in value
        )
    )


def _validate(entry: dict[str, object]) -> None:
    for name in ("Id", "Name", "License", "LicenseId"):
        if not isinstance(entry.get(name), str) or not str(entry[name]).strip():
            raise ValueError(f"QtBase attribution requires a nonempty {name}")
    for name, value in entry.items():
        if name in _TEXT_FIELDS and (
            not isinstance(value, str) or (name in _CRITICAL and not value.strip())
        ):
            raise ValueError(f"QtBase attribution {name} has invalid text")
        if name in _TEXT_OR_LIST and not (
            (isinstance(value, str) and (bool(value.strip()) or name != "Files"))
            or _strings(value, nonempty=name == "Files")
        ):
            raise ValueError(f"QtBase attribution {name} must contain text")
        if name in {"LicenseFiles", "QtParts"} and not _strings(
            value, nonempty=name == "LicenseFiles"
        ):
            raise ValueError(f"QtBase attribution {name} has an invalid text list")
        if name == "SecurityCritical" and not isinstance(value, bool):
            raise ValueError("QtBase attribution SecurityCritical must be boolean")
        if name == "Comment" and not isinstance(value, (str, dict)):
            raise ValueError("QtBase attribution Comment must be text or an object")


def parse_attributions(
    payload: bytes,
    relative: str,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    warnings: list[dict[str, object]] = []

    def pairs(values: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in values:
            if key in result:
                if key in _CRITICAL:
                    raise ValueError(
                        f"Duplicate critical QtBase attribution key: {key}"
                    )
                warnings.append(
                    {"file": relative, "code": "duplicate_metadata_key", "key": key}
                )
            result[key] = value
        return result

    def invalid_constant(value: str) -> object:
        raise ValueError(f"Invalid QtBase attribution JSON constant: {value}")

    def finite_float(value: str) -> float:
        parsed = float(value)
        if not math.isfinite(parsed):
            raise ValueError("QtBase attribution numbers must be finite")
        return parsed

    text = payload.decode("utf-8")
    try:
        json.loads(text, parse_constant=invalid_constant, parse_float=finite_float)
    except json.JSONDecodeError:
        warnings.append({"file": relative, "code": "nonstandard_json_strings"})
    decoded = json.loads(
        text,
        strict=False,
        object_pairs_hook=pairs,
        parse_constant=invalid_constant,
        parse_float=finite_float,
    )
    raw_entries = decoded if isinstance(decoded, list) else [decoded]
    if not raw_entries or len(raw_entries) > ENTRY_LIMIT:
        raise ValueError("QtBase attribution entry count is outside its limits")
    entries: list[dict[str, object]] = []
    for entry in raw_entries:
        if not isinstance(entry, dict):
            raise ValueError("QtBase attribution entries must be objects")
        record = cast(dict[str, object], entry)
        _validate(record)
        entries.append(record)
    return entries, warnings
