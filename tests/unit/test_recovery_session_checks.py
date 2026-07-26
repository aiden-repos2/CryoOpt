from typing import cast

import pytest
from tools.desktop.recovery_session_checks import recovered_session_checks

from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.validation import ValidationReport
from cryoopt.gui.project_session import ProjectSession


def restored() -> tuple[ProjectSession, ProjectSession, bytes, dict[str, object]]:
    initial = ProjectSession({"state": "initial"})
    session = ProjectSession({"state": "recovered"})
    source: dict[str, object] = {
        "source_path": "/test/project.json",
        "source_hash": "hash",
    }
    session.mark_recovered("/test/project.json", "hash")
    return session, initial, session.data, source


def test_all_original_restored_session_conditions_are_named_and_pass() -> None:
    session, initial, expected, source = restored()
    checks = recovered_session_checks(session, initial, expected, source)
    assert len(checks) == 10 and all(checks.values())
    assert session.dirty and session.result is None and session.validation is None


@pytest.mark.parametrize(
    "failure",
    (
        "prepared_present",
        "new_session",
        "draft_matches",
        "dirty",
        "source_path_matches",
        "source_hash_matches",
        "no_result",
        "no_validation",
        "result_not_current",
        "validation_not_current",
    ),
)
def test_each_previous_rejection_is_still_a_rejection(failure: str) -> None:
    session, initial, expected, source = restored()
    prepared: dict[str, object] | None = source
    if failure == "prepared_present":
        prepared = None
    elif failure == "new_session":
        initial = session
    elif failure == "draft_matches":
        expected = b"different draft"
    elif failure == "dirty":
        session.mark_saved(session.data, "/test/project.json", "hash")
    elif failure == "source_path_matches":
        session.source_path = "/different.json"
    elif failure == "source_hash_matches":
        session.source_hash = "different"
    elif failure in {"no_result", "result_not_current"}:
        session.result = cast(AnalysisRun, object())
        if failure == "result_not_current":
            session.result_generation = session.generation
    else:
        session.validation = cast(ValidationReport, object())
        if failure == "validation_not_current":
            session.validation_generation = session.generation
    checks = recovered_session_checks(session, initial, expected, prepared)
    assert checks[failure] is False
    assert not all(checks.values())


def test_active_request_is_not_silently_added_as_a_data_acceptance_condition() -> None:
    session, initial, expected, source = restored()
    request = session.request("open")
    assert all(recovered_session_checks(session, initial, expected, source).values())
    assert session.active_request is request
