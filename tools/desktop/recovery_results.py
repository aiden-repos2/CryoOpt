"""Reconcile actual dialog recovery outcomes with their retained source files."""

from uuid import UUID

from cryoopt.gui.recovery_store import read_recovery
from tools.desktop.build_inventory import file_hash
from tools.desktop.recovery_records import (
    RecoveryRequest,
    read_object,
    recovery_path,
    verify_saved,
)


def dialog_actions(request: RecoveryRequest) -> list[str]:
    actions = [
        "Recovery copies: OK",
        "Inspect local draft: Cancel",
        "Recovery copies: OK",
        "Inspect local draft: Recover copy",
    ]
    if request.case == "valid":
        return [*actions, "Save project as: Save"]
    return [*actions, "Save local draft: Save", "Save local draft: Yes"]


def saved_file_evidence(
    request: RecoveryRequest, prepared: dict[str, object]
) -> dict[str, object]:
    verify_saved(request)
    old = recovery_path(request, str(prepared["session_id"]))
    if request.case == "valid":
        if old.exists():
            raise ValueError("Explicit project save left the recovered private copy")
    elif file_hash(old) != prepared["recovery_hash"]:
        raise ValueError("Explicit draft save changed the original recovery copy")
    return {
        "saved_path": str(request.destination),
        "saved_hash": file_hash(request.destination),
    }


def verify_recovered(
    request: RecoveryRequest,
    prepared: dict[str, object],
    *,
    frozen: bool,
    pid: int | None = None,
    qt_platform: str | None = None,
) -> dict[str, object]:
    record = read_object(request.directory / "recovered.json")
    expected: dict[str, object] = {
        "status": "passed",
        "phase": "recover",
        "case": request.case,
        "token": request.token,
        "restored_draft_hash": prepared["draft_hash"],
        "restored_source_path": prepared["source_path"],
        "restored_source_hash": prepared["source_hash"],
        "saved_path": str(request.destination),
        "saved_hash": file_hash(request.destination),
        "validation_status": "valid" if request.case == "valid" else "invalid",
        "dialog_actions": dialog_actions(request),
        "errors": [],
        "saved_dirty": request.case == "invalid-text",
    }
    if any(record.get(key) != value for key, value in expected.items()) or any(
        record.get(key) is not True
        for key in (
            "cancel_preserved_session_and_copy",
            "restored_dirty",
            "no_restored_results",
            "source_unchanged",
        )
    ):
        raise ValueError(
            "Restarted recovery evidence does not match the interrupted session"
        )
    process, identity = record.get("pid"), record.get("recovered_session_id")
    if (
        record.get("frozen") is not frozen
        or record.get("saved_dirty") is not (request.case == "invalid-text")
        or type(process) is not int
        or process <= 0
        or (pid is not None and process != pid)
        or process == prepared["pid"]
        or (qt_platform is not None and record.get("qt_platform") != qt_platform)
        or not isinstance(identity, str)
        or str(UUID(identity)) != identity
        or identity == prepared["session_id"]
    ):
        raise ValueError("Restarted recovery process/session identity does not match")
    saved_file_evidence(request, prepared)
    if (
        request.case == "invalid-text"
        and read_recovery(request.destination).session_id != identity
    ):
        raise ValueError("Saved draft does not match the recovered session identity")
    return record
