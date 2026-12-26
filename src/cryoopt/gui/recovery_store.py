"""Private, bounded recovery copies and explicit draft files; never source writes."""

import json
import os
import tempfile
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from cryoopt.gui.project_session import draft_bytes
from cryoopt.io.project_json import load_project_json
from cryoopt.json_types import JsonValue
from cryoopt.validation_limits import MAX_PROJECT_BYTES

MAX_RECOVERY_BYTES = MAX_PROJECT_BYTES + 64 * 1024
MAX_RECOVERY_FILES = 20


@dataclass(frozen=True, slots=True)
class RecoveryRecord:
    session_id: str
    data: bytes
    source_path: str | None
    source_hash: str | None
    saved_at_utc: str


def make_recovery(
    session_id: str,
    data: bytes,
    source_path: str | None,
    source_hash: str | None,
) -> RecoveryRecord:
    return RecoveryRecord(
        str(UUID(session_id)),
        draft_bytes(load_project_json(data)),
        source_path,
        source_hash,
        datetime.now(UTC).isoformat(),
    )


def recovery_bytes(record: RecoveryRecord) -> bytes:
    envelope = {
        "kind": "cryoopt-local-draft",
        "draft_version": 1,
        "session_id": str(UUID(record.session_id)),
        "source_path": record.source_path,
        "source_hash": record.source_hash,
        "saved_at_utc": record.saved_at_utc,
        "draft": load_project_json(record.data),
    }
    data = json.dumps(envelope, ensure_ascii=False, allow_nan=False).encode()
    if len(data) > MAX_RECOVERY_BYTES:
        raise ValueError("Recovery copy exceeds the local draft size limit.")
    return data


def read_recovery(path: str | Path) -> RecoveryRecord:
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_RECOVERY_BYTES + 1)
    if len(data) > MAX_RECOVERY_BYTES:
        raise ValueError("Recovery copy exceeds the local draft size limit.")
    try:
        envelope = json.loads(data, object_pairs_hook=_unique_keys)
    except (RecursionError, UnicodeDecodeError, ValueError) as exc:
        raise ValueError("Malformed local draft JSON.") from exc
    if not isinstance(envelope, dict) or (
        envelope.get("kind") != "cryoopt-local-draft"
        or type(envelope.get("draft_version")) is not int
        or envelope["draft_version"] != 1
    ):
        raise ValueError("Not a supported CryoOpt local draft.")
    if set(envelope) != {
        "kind",
        "draft_version",
        "session_id",
        "source_path",
        "source_hash",
        "saved_at_utc",
        "draft",
    }:
        raise ValueError("Local draft envelope has missing or unknown fields.")
    for key in ("source_path", "source_hash"):
        if envelope[key] is not None and not isinstance(envelope[key], str):
            raise ValueError(f"Invalid local draft {key}.")
        if isinstance(envelope[key], str) and len(envelope[key]) > 4096:
            raise ValueError(f"Local draft {key} is too long.")
    if not isinstance(envelope["session_id"], str) or not isinstance(
        envelope["saved_at_utc"], str
    ):
        raise ValueError("Invalid recovery identity or timestamp.")
    when = datetime.fromisoformat(envelope["saved_at_utc"])
    if when.utcoffset() != UTC.utcoffset(when):
        raise ValueError("Recovery timestamp must use UTC.")
    draft = json.dumps(envelope["draft"], allow_nan=False).encode()
    return RecoveryRecord(
        str(UUID(envelope["session_id"])),
        draft_bytes(load_project_json(draft)),
        envelope["source_path"],
        envelope["source_hash"],
        when.isoformat(),
    )


def _unique_keys(pairs: Iterable[tuple[str, JsonValue]]) -> dict[str, JsonValue]:
    result: dict[str, JsonValue] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate local draft key: {key}")
        result[key] = value
    return result


def is_draft_path(path: Path) -> bool:
    return os.path.normcase(path.suffix) == ".cryodraft"


def write_draft(
    path: str | Path, record: RecoveryRecord, *, overwrite: bool = False
) -> None:
    destination = Path(path)
    if not is_draft_path(destination):
        raise ValueError("Local draft files must use the .cryodraft extension.")
    _write_private(destination, recovery_bytes(record), overwrite=overwrite)


class RecoveryStore:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def entries(self) -> tuple[Path, ...]:
        if not self.directory.exists():
            return ()
        entries = tuple(
            path
            for path in self.directory.glob("*.cryodraft")
            if path.is_file() and not path.is_symlink()
        )
        if len(entries) > MAX_RECOVERY_FILES:
            raise ValueError(
                "Too many recovery records; inspect and discard copies first."
            )
        return tuple(sorted(entries))

    def save(self, record: RecoveryRecord) -> Path:
        name = str(UUID(record.session_id)) + ".cryodraft"
        destination = self.directory / name
        if not destination.exists() and len(self.entries()) >= MAX_RECOVERY_FILES:
            raise ValueError(
                "Recovery storage is full; no earlier copies were removed."
            )
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        _write_private(destination, recovery_bytes(record), overwrite=True)
        return destination

    def discard(
        self, session_id: str, *, expected: RecoveryRecord | None = None
    ) -> None:
        destination = self.directory / (str(UUID(session_id)) + ".cryodraft")
        if destination.is_symlink():
            raise ValueError("Refusing a symbolic-link recovery record.")
        if destination.exists():
            current = read_recovery(destination)
            if current.session_id != session_id or (
                expected is not None and current != expected
            ):
                raise ValueError(
                    "Recovery copy changed since inspection; it was not discarded."
                )
        destination.unlink(missing_ok=True)


def _write_private(path: Path, data: bytes, *, overwrite: bool) -> None:
    if path.is_symlink():
        raise ValueError("Draft destination cannot be a symbolic link.")
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if overwrite:
            os.replace(temporary, path)
        else:
            os.link(temporary, path)
            os.unlink(temporary)
    except BaseException:
        with suppress(FileNotFoundError):
            os.unlink(temporary)
        raise
