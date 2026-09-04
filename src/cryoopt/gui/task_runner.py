"""A serial Qt worker lane with immediate discard-only cancellation."""

import traceback
from collections.abc import Callable
from dataclasses import dataclass
from threading import Event

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

from cryoopt.contracts.validation import ValidationReport
from cryoopt.gui.project_storage import SaveValidationError
from cryoopt.gui.session_requests import SessionRequest


@dataclass(frozen=True, slots=True)
class TaskFailure:
    message: str
    expected: bool
    developer_traceback: str | None = None
    validation_report: ValidationReport | None = None


@dataclass(frozen=True, slots=True)
class TaskCompletion:
    request: SessionRequest
    outcome: object | None
    failure: TaskFailure | None
    cancelled: bool


class _Signals(QObject):
    finished = Signal(object)


class _Work(QRunnable):
    def __init__(
        self,
        request: SessionRequest,
        operation: Callable[[Callable[[], bool]], object],
    ) -> None:
        super().__init__()
        self.request = request
        self.operation = operation
        self.cancelled = Event()
        self.signals = _Signals()

    @Slot()
    def run(self) -> None:
        outcome: object | None = None
        failure: TaskFailure | None = None
        if not self.cancelled.is_set():
            try:
                outcome = self.operation(self.cancelled.is_set)
            except SaveValidationError as exc:
                failure = TaskFailure(
                    f"Save validation: {exc.report.status.value}. {exc}",
                    True,
                    validation_report=exc.report,
                )
            except (OSError, ValueError) as exc:
                failure = TaskFailure(str(exc)[:2000], True)
            except Exception:
                failure = TaskFailure(
                    "An unexpected error occurred. Inspect details before retrying.",
                    False,
                    traceback.format_exc(),
                )
        cancelled = self.cancelled.is_set()
        self.signals.finished.emit(
            TaskCompletion(
                self.request,
                None if cancelled else outcome,
                None if cancelled else failure,
                cancelled,
            )
        )


class TaskRunner(QObject):
    completed = Signal(object)
    busy_changed = Signal(bool)
    idle = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._jobs: dict[str, _Work] = {}

    @property
    def pending_count(self) -> int:
        return len(self._jobs)

    def submit(self, request: SessionRequest, operation: Callable[[], object]) -> None:
        self.submit_cancellable(request, lambda _: operation())

    def submit_cancellable(
        self,
        request: SessionRequest,
        operation: Callable[[Callable[[], bool]], object],
    ) -> None:
        if request.request_id in self._jobs:
            raise ValueError("This request is already queued.")
        job = _Work(request, operation)
        job.signals.finished.connect(self._finished)
        was_idle = not self._jobs
        self._jobs[request.request_id] = job
        self._pool.start(job)
        if was_idle:
            self.busy_changed.emit(True)

    def cancel(self, request_id: str) -> None:
        if request_id in self._jobs:
            self._jobs[request_id].cancelled.set()

    def cancel_all(self) -> None:
        for job in self._jobs.values():
            job.cancelled.set()

    @Slot(object)
    def _finished(self, completion: TaskCompletion) -> None:
        self._jobs.pop(completion.request.request_id, None)
        self.completed.emit(completion)
        if not self._jobs:
            self.busy_changed.emit(False)
            self.idle.emit()
