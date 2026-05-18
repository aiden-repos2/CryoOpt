import pytest

from cryoopt.application.validate_project import validate_project_bytes
from cryoopt.gui.project_session import ProjectSession
from cryoopt.io.project_json import load_project_json
from cryoopt.json_types import JsonValue


def test_session_detaches_input_and_keeps_invalid_numeric_text() -> None:
    draft: dict[str, JsonValue] = {"schema_version": 1, "value": "1e-"}
    session = ProjectSession(draft)
    draft["value"] = 2
    session.draft["value"] = 3
    assert session.draft["value"] == "1e-"
    assert not session.dirty


def test_edit_undo_redo_are_monotonic_and_never_accept_old_requests() -> None:
    session = ProjectSession({"schema_version": 1})
    request = session.request("validate")
    session.edit({"schema_version": 1, "value": "-"})
    assert not session.accepts(request)
    assert session.undo()
    assert not session.dirty
    assert session.generation == 2
    assert not session.accepts(request)
    assert session.redo()
    assert session.generation == 3
    assert session.draft["value"] == "-"


def test_cancellation_and_request_replacement_discard_late_results() -> None:
    session = ProjectSession({"schema_version": 1})
    first = session.request("validate")
    second = session.request("validate")
    report = validate_project_bytes(b"{}")
    assert not session.finish(first, report)
    session.cancel()
    assert not session.finish(second, report)
    assert session.validation is None


def test_validation_and_result_become_stale_without_erasing_evidence() -> None:
    session = ProjectSession({"schema_version": 1})
    report = validate_project_bytes(b"{}")
    assert session.finish(session.request("validate"), report)
    assert session.finish(session.request("analyze"), report)
    assert session.result_current and session.validation_current
    session.edit({"schema_version": 1, "value": 1})
    assert not session.result_current and not session.validation_current
    assert session.validation is report and session.result is report


def test_history_caps_do_not_discard_current_or_saved_snapshot() -> None:
    session = ProjectSession({"n": 0}, history_limit=2, history_bytes=30)
    for n in range(1, 5):
        session.edit({"n": n})
    assert session.draft == {"n": 4}
    assert session.undo() and session.undo()
    assert not session.undo()
    assert session.draft == {"n": 2}
    assert session.dirty


def test_save_completion_preserves_edits_made_during_save() -> None:
    session = ProjectSession({"n": 0})
    session.edit({"n": 1})
    saving = session.data
    session.edit({"n": 2})
    session.mark_saved(saving, "/project.json", "sha256:file")
    assert session.dirty
    assert session.draft == {"n": 2}
    assert load_project_json(saving) == {"n": 1}


def test_invalid_draft_rejected_without_destroying_session() -> None:
    session = ProjectSession({"n": 1})
    with pytest.raises(ValueError):
        session.edit({"n": float("nan")})
    assert session.draft == {"n": 1}
    assert session.generation == 0


def test_recovered_draft_never_claims_to_be_saved() -> None:
    session = ProjectSession({"schema_version": 1, "value": "1e-"})
    session.mark_recovered("/source.json", "sha256:source")
    assert session.dirty
    assert session.source_path == "/source.json"


def test_invalid_validation_does_not_destroy_last_valid_snapshot(
    reference_bytes: bytes,
) -> None:
    session = ProjectSession(load_project_json(reference_bytes))
    valid = validate_project_bytes(reference_bytes)
    session.finish(session.request("validate"), valid)
    session.edit({"schema_version": 1})
    invalid = validate_project_bytes(session.data)
    session.finish(session.request("validate"), invalid)
    assert session.validation is invalid
    assert session.last_valid_report is valid
