"""Bounded identities and exact files for the disposable recovery check."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast
from uuid import UUID, uuid4

from cryoopt.application.reference_projects import reference_project_bytes
from cryoopt.gui.editors.draft_values import set_value
from cryoopt.gui.project_session import draft_bytes
from cryoopt.gui.project_storage import content_hash
from cryoopt.gui.recovery_store import RecoveryRecord, read_recovery
from cryoopt.io.project_json import (
    load_project_json,
    load_system_project,
    read_project_bytes,
)
from tools.desktop.build_inventory import file_hash, write_json

type RecoveryCase = Literal["valid", "invalid-text"]
ABRUPT_EXIT = 86
CASES: tuple[RecoveryCase, ...] = ("valid", "invalid-text")


@dataclass(frozen=True)
class RecoveryRequest:
    directory: Path
    case: RecoveryCase
    token: str

    @property
    def project(self) -> Path:
        return self.directory / "project.json"

    @property
    def store(self) -> Path:
        return self.directory / "recovery"

    @property
    def destination(self) -> Path:
        name = "saved-project.json" if self.case == "valid" else "saved.cryodraft"
        return self.directory / name


def edit_field(case: RecoveryCase) -> tuple[str, str]:
    if case == "valid":
        return "/metadata/title", "Recovered after abrupt exit"
    return "/scenarios/0/system/nodes/1/temperature/value", "1e-"


def expected_draft(case: RecoveryCase) -> bytes:
    document = load_project_json(reference_project_bytes())
    path, text = edit_field(case)
    parts = tuple(int(part) if part.isdigit() else part for part in path[1:].split("/"))
    set_value(document, parts, text)
    return draft_bytes(document)


def setup_case(directory: Path, case: RecoveryCase) -> RecoveryRequest:
    directory.mkdir(exist_ok=False)
    request = RecoveryRequest(directory.absolute(), case, str(uuid4()))
    write_json(directory / "request.json", {"case": case, "token": request.token})
    with request.project.open("xb") as stream:
        stream.write(reference_project_bytes())
    return request


def read_object(path: Path) -> dict[str, object]:
    if path.is_symlink():
        raise ValueError("Recovery evidence must not be a symbolic link")
    with path.open("rb") as stream:
        data = stream.read(65537)
    if len(data) > 65536:
        raise ValueError("Recovery evidence exceeds its size limit")
    return cast(dict[str, object], load_project_json(data))


def load_request(directory: Path, token: str) -> RecoveryRequest:
    if directory.is_symlink():
        raise ValueError("Recovery workspace must not be a symbolic link")
    record = read_object(directory / "request.json")
    case = record.get("case")
    if (
        set(record) != {"case", "token"}
        or case not in CASES
        or str(UUID(token)) != token
        or record["token"] != token
    ):
        raise ValueError("Recovery request identity does not match")
    request = RecoveryRequest(directory.absolute(), case, token)
    check_source(request)
    if request.store.is_symlink():
        raise ValueError("Recovery storage must not be a symbolic link")
    return request


def check_source(request: RecoveryRequest) -> None:
    if (
        request.project.is_symlink()
        or read_project_bytes(request.project) != reference_project_bytes()
    ):
        raise ValueError("Original recovery-check project changed")


def recovery_path(request: RecoveryRequest, session_id: str) -> Path:
    if str(UUID(session_id)) != session_id:
        raise ValueError("Recovery session identity is not canonical")
    return request.store / (session_id + ".cryodraft")


def check_copy(request: RecoveryRequest, session_id: str) -> RecoveryRecord:
    check_source(request)
    path = recovery_path(request, session_id)
    if request.store.is_symlink() or path.is_symlink():
        raise ValueError("Recovery copy must not be a symbolic link")
    record = read_recovery(path)
    if (
        record.session_id != session_id
        or record.source_path != str(request.project)
        or record.source_hash != content_hash(reference_project_bytes())
        or record.data != expected_draft(request.case)
    ):
        raise ValueError("Recovery copy differs from the edited source session")
    return record


def ready_record(
    request: RecoveryRequest, session_id: str, *, frozen: bool, pid: int
) -> dict[str, object]:
    check_copy(request, session_id)
    path = recovery_path(request, session_id)
    return {
        "status": "ready-for-abrupt-exit",
        "case": request.case,
        "token": request.token,
        "frozen": frozen,
        "pid": pid,
        "session_id": session_id,
        "source_path": str(request.project),
        "source_hash": file_hash(request.project),
        "draft_hash": content_hash(expected_draft(request.case)),
        "recovery_path": str(path),
        "recovery_hash": file_hash(path),
    }


def verify_ready(
    request: RecoveryRequest, *, frozen: bool, pid: int | None = None
) -> dict[str, object]:
    record = read_object(request.directory / "prepared.json")
    identity = record.get("session_id")
    process = record.get("pid")
    if not isinstance(identity, str) or type(process) is not int or process <= 0:
        raise ValueError("Invalid recovery readiness identity")
    expected = ready_record(request, identity, frozen=frozen, pid=process)
    if (
        record != expected
        or record.get("frozen") is not frozen
        or (pid is not None and process != pid)
    ):
        raise ValueError("Recovery readiness does not match the interrupted process")
    return record


def verify_saved(request: RecoveryRequest) -> None:
    check_source(request)
    if request.destination.is_symlink():
        raise ValueError("Recovery save destination must not be a symbolic link")
    data = expected_draft(request.case)
    if request.case == "valid":
        if load_system_project(read_project_bytes(request.destination)) != (
            load_system_project(data)
        ):
            raise ValueError("Explicit project save changed recovered inputs")
    else:
        record = read_recovery(request.destination)
        if (
            record.data != data
            or record.source_path != str(request.project)
            or record.source_hash != content_hash(reference_project_bytes())
        ):
            raise ValueError(
                "Explicit draft save changed recovered invalid text or source"
            )
