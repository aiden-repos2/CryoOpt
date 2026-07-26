"""Named, unchanged acceptance conditions for a restored diagnostic session."""

from cryoopt.gui.project_session import ProjectSession


def recovered_session_checks(
    session: ProjectSession,
    initial: ProjectSession,
    expected: bytes,
    prepared: dict[str, object] | None,
) -> dict[str, bool]:
    source = prepared if prepared is not None else {}
    return {
        "prepared_present": prepared is not None,
        "new_session": session is not initial,
        "draft_matches": session.data == expected,
        "dirty": session.dirty,
        "source_path_matches": session.source_path == source.get("source_path"),
        "source_hash_matches": session.source_hash == source.get("source_hash"),
        "no_result": session.result is None,
        "no_validation": session.validation is None,
        "result_not_current": not session.result_current,
        "validation_not_current": not session.validation_current,
    }
