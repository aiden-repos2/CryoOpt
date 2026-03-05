"""Deterministic validation-report serialization."""

import json
import os
import tempfile
from contextlib import suppress
from pathlib import Path

from cryoopt.contracts.validation import ValidationReport


def validation_report_json(
    report: ValidationReport, *, indent: int | None = 2
) -> bytes:
    payload = report.model_dump(mode="json", exclude_none=True)
    return (
        json.dumps(
            payload,
            indent=indent,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":") if indent is None else None,
        )
        + "\n"
    ).encode()


def write_validation_report(path: str | Path, report: ValidationReport) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    data = validation_report_json(report)
    handle, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", dir=destination.parent
    )
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, destination)
    except BaseException:
        with suppress(FileNotFoundError):
            os.unlink(temporary_name)
        raise
