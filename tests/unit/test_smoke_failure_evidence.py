"""Exercise failure-report method bodies with inert Qt boundaries, no QApplication."""

import json
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest
from tests.unit._chart_readiness_fixture import methods, smoke_workflow


def workflow(phase: str = "chart", elapsed: float = 1) -> Any:
    cls = methods(
        "tools/desktop/smoke_workflow.py",
        "SmokeWorkflow",
        {"advance", "_advance", "_fail", "_close"},
        {
            "time": SimpleNamespace(monotonic=lambda: elapsed),
            "content_hash": lambda data: "hash",
            "read_project_bytes": lambda path: b"saved",
        },
    )
    smoke = cls()
    smoke.started = 0
    smoke.phase = phase
    smoke.report = {"status": "running"}
    smoke.project = Path("/diagnostic/project.json")
    smoke.output = Path("/diagnostic/output")
    smoke.data = b"saved"
    smoke.chart_ready = False
    smoke.probe_pending = False
    smoke._probe_completed = False
    smoke.outputs = None
    smoke.timer = SimpleNamespace(stop=Mock())
    smoke.application = SimpleNamespace(exit=Mock())
    session = SimpleNamespace(
        source_path=str(smoke.project),
        source_hash="hash",
        generation=3,
        active_request=SimpleNamespace(
            kind="render",
            generation=3,
            data=b"secret-data",
            source_path="secret-path",
            request_id="secret-id",
        ),
        validation_current=True,
        validation=SimpleNamespace(status=SimpleNamespace(value="valid")),
        result_current=False,
        result=None,
    )
    runner = SimpleNamespace(pending_count=0)
    smoke.window = SimpleNamespace(
        errors=[],
        session=session,
        jobs=SimpleNamespace(
            runner=runner,
            cancel=Mock(side_effect=lambda: setattr(session, "active_request", None)),
        ),
        results=SimpleNamespace(
            plot=SimpleNamespace(loaded_document=(1, "secret-url")),
            tabs=SimpleNamespace(setCurrentWidget=Mock()),
        ),
        result_actions=SimpleNamespace(documents=SimpleNamespace(close=Mock())),
        recovery=SimpleNamespace(timer=SimpleNamespace(stop=Mock())),
        analysis=SimpleNamespace(validate=Mock(), analyze=Mock()),
        grab=lambda: SimpleNamespace(save=Mock(return_value=True)),
        isVisible=lambda: False,
        close=Mock(),
    )
    return smoke


@pytest.mark.parametrize(
    "phase", ["open", "validate", "analyze", "chart", "outputs", "report"]
)
def test_timeout_retains_phase_and_observes_before_cancellation(phase: str) -> None:
    smoke = workflow(phase, elapsed=121)
    smoke.advance()
    assert smoke.phase == "closing"
    assert smoke.report["status"] == "failed"
    assert smoke.report["errors"] == ["Desktop smoke timed out after 120 seconds"]
    assert smoke.report["failure"] == {
        "phase": phase,
        "pending_jobs": 0,
        "active_request": {"kind": "render", "generation": 3},
        "session_generation": 3,
        "validation_current": True,
        "validation_status": "valid",
        "result_current": False,
        "result_type": None,
        "chart_document_loaded": True,
        "chart_probe_pending": False,
        "chart_probe_completed": False,
        "chart_probe_passed": False,
    }
    assert smoke.window.session.active_request is None
    assert "secret" not in json.dumps(smoke.report["failure"])
    smoke.window.jobs.cancel.assert_called_once()
    smoke.advance()
    smoke.application.exit.assert_called_once_with(1)


def test_exception_retains_original_message_and_actual_phase() -> None:
    smoke = workflow("open")
    smoke.window.session.source_hash = "unexpected"
    smoke.advance()
    assert smoke.phase == "failed"
    assert smoke.window.errors == [
        "ValueError: opened project differs from the requested input"
    ]
    assert smoke.report["failure"]["phase"] == "open"
    smoke.advance()
    assert smoke.report["status"] == "failed"
    assert smoke.report["failure"]["phase"] == "open"
    assert smoke.report["errors"] == smoke.window.errors


def test_existing_window_error_records_the_phase_before_failure() -> None:
    smoke = workflow("validate")
    smoke.window.errors.append("Validation delivery failed")
    smoke.advance()
    assert smoke.report["status"] == "failed"
    assert smoke.report["failure"]["phase"] == "validate"
    assert smoke.report["errors"] == ["Validation delivery failed"]


def test_waiting_for_cancelled_job_does_not_overwrite_first_snapshot() -> None:
    smoke = workflow("analyze", elapsed=121)
    smoke.window.jobs.runner.pending_count = 2
    smoke.advance()
    first = dict(smoke.report["failure"])
    assert smoke.phase == "failed" and first["pending_jobs"] == 2
    smoke.window.jobs.runner.pending_count = 0
    smoke.window.session.generation = 4
    smoke.advance()
    assert smoke.report["status"] == "failed"
    assert smoke.report["failure"] == first


class UnavailablePlot:
    @property
    def loaded_document(self) -> object:
        raise RuntimeError("sensitive widget details must not be recorded")


class UnavailableRunner:
    @property
    def pending_count(self) -> int:
        raise LookupError("counter unavailable")


def test_observation_errors_do_not_mask_original_failure_or_other_fields() -> None:
    smoke = workflow("outputs")
    smoke.window.results.plot = UnavailablePlot()
    smoke.window.jobs.runner = UnavailableRunner()
    smoke._advance = Mock(side_effect=OSError("original operation failure"))
    smoke.advance()
    assert smoke.phase == "failed"
    assert smoke.window.errors == ["OSError: original operation failure"]
    failure = smoke.report["failure"]
    assert failure["phase"] == "outputs"
    assert failure["pending_jobs"] == {"observation_error": "LookupError"}
    assert failure["chart_document_loaded"] == {"observation_error": "RuntimeError"}
    assert failure["validation_status"] == "valid"
    assert failure["session_generation"] == 3
    assert "sensitive" not in json.dumps(failure)


def test_no_active_request_or_loaded_result_is_reported_as_absent() -> None:
    smoke = workflow("open")
    smoke.window.session.active_request = None
    smoke.window.session.validation = None
    smoke.window.session.validation_current = False
    smoke.window.results.plot.loaded_document = None
    smoke._fail()
    failure = smoke.report["failure"]
    assert failure["active_request"] is None
    assert failure["validation_status"] is None
    assert failure["validation_current"] is False
    assert failure["result_type"] is None
    assert failure["chart_document_loaded"] is False


def test_success_report_and_exit_are_unchanged_without_failure_snapshot() -> None:
    smoke = workflow("report", elapsed=7)
    smoke.chart_ready = True
    smoke._close(True)
    assert smoke.report == {
        "status": "passed",
        "source_project_unchanged": True,
        "errors": [],
        "offline_plotly_rendered": True,
        "elapsed_seconds": 7,
    }
    assert smoke.phase == "closing"
    smoke.advance()
    smoke.window.jobs.cancel.assert_not_called()
    smoke.application.exit.assert_called_once_with(0)


def test_failed_source_recheck_records_report_phase_without_changing_error() -> None:
    smoke = workflow("report")
    smoke.data = b"changed"
    smoke._close(True)
    assert smoke.report["status"] == "failed"
    assert smoke.report["failure"]["phase"] == "report"
    assert smoke.report["errors"] == ["Source project changed during the smoke test"]


@pytest.mark.parametrize("accepted", [False, True])
def test_probe_completion_is_diagnostic_only(accepted: bool) -> None:
    harness = smoke_workflow()
    harness.plot.loaded_document = (1, "chart.html")
    harness.workflow._probe_chart()
    assert harness.workflow.probe_pending is True
    assert harness.workflow._probe_completed is False
    callback: Callable[[object], None] = harness.callbacks.pop()
    callback(accepted)
    assert harness.workflow.probe_pending is False
    assert harness.workflow._probe_completed is True
    assert harness.workflow.chart_ready is accepted
    if not accepted:
        harness.workflow._probe_chart()
        assert harness.workflow._probe_completed is False
        assert harness.workflow.probe_pending is True
