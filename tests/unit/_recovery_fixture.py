from uuid import uuid4

from tools.desktop.build_inventory import file_hash, write_json
from tools.desktop.recovery_records import RecoveryRequest, expected_draft, ready_record
from tools.desktop.recovery_results import dialog_actions

from cryoopt.application.reference_projects import reference_project_bytes
from cryoopt.gui.project_storage import content_hash, save_project
from cryoopt.gui.recovery_store import RecoveryStore, make_recovery, write_draft


def prepared(request: RecoveryRequest, *, pid: int = 101) -> dict[str, object]:
    identity = str(uuid4())
    RecoveryStore(request.store).save(
        make_recovery(
            identity,
            expected_draft(request.case),
            str(request.project),
            content_hash(reference_project_bytes()),
        )
    )
    record = ready_record(request, identity, frozen=True, pid=pid)
    write_json(request.directory / "prepared.json", record)
    return record


def recovered(
    request: RecoveryRequest, before: dict[str, object], *, pid: int = 102
) -> dict[str, object]:
    identity = str(uuid4())
    if request.case == "valid":
        save_project(expected_draft(request.case), request.destination)
        RecoveryStore(request.store).discard(str(before["session_id"]))
    else:
        write_draft(
            request.destination,
            make_recovery(
                identity,
                expected_draft(request.case),
                str(request.project),
                content_hash(reference_project_bytes()),
            ),
        )
    record = {
        "status": "passed",
        "phase": "recover",
        "case": request.case,
        "token": request.token,
        "frozen": True,
        "pid": pid,
        "python": "test",
        "platform": "test",
        "qt_platform": "test",
        "errors": [],
        "cancel_preserved_session_and_copy": True,
        "restored_dirty": True,
        "no_restored_results": True,
        "source_unchanged": True,
        "restored_draft_hash": before["draft_hash"],
        "restored_source_path": before["source_path"],
        "restored_source_hash": before["source_hash"],
        "recovered_session_id": identity,
        "validation_status": "valid" if request.case == "valid" else "invalid",
        "dialog_actions": dialog_actions(request),
        "saved_dirty": request.case == "invalid-text",
        "saved_path": str(request.destination),
        "saved_hash": file_hash(request.destination),
    }
    write_json(request.directory / "recovered.json", record)
    return record
