"""Dispatch immutable work and reject responses from superseded sessions or drafts."""

import traceback
from collections.abc import Callable
from typing import TYPE_CHECKING
from uuid import uuid4

from PySide6.QtCore import QObject, Slot

from cryoopt.gui.session_requests import RequestKind, SessionRequest
from cryoopt.gui.task_runner import TaskCompletion, TaskRunner

if TYPE_CHECKING:
    from cryoopt.gui.main_window import MainWindow

type Delivery = Callable[[SessionRequest, object], None]


class JobController(QObject):
    def __init__(self, window: "MainWindow") -> None:
        super().__init__(window)
        self.window = window
        self.runner = TaskRunner(self)
        self._deliveries: dict[str, Delivery] = {}
        self._mutating: set[str] = set()
        self._background: set[str] = set()
        self._render_keys: dict[str, str] = {}
        self._latest_renders: dict[str, SessionRequest] = {}
        self._delivery_depth = 0
        self.runner.completed.connect(self._completed)
        self.runner.busy_changed.connect(window.show_busy)
        self.runner.idle.connect(window.work_finished)

    @property
    def settled(self) -> bool:
        """No workers or result callbacks remain, including nested modal delivery."""
        return self.runner.pending_count == 0 and self._delivery_depth == 0

    def start(
        self,
        kind: RequestKind,
        operation: Callable[[SessionRequest], object],
        deliver: Delivery,
        *,
        mutating: bool = False,
    ) -> None:
        if self._mutating:
            self.window.show_message("Wait for the file write to finish.")
            return
        self.cancel()
        request = self.window.session.request(kind)
        self._deliveries[request.request_id] = deliver
        if mutating:
            self._mutating.add(request.request_id)
            self.window.lock_editing(True)
        self.window.show_message(f"{kind.capitalize()} in progress...")
        self.runner.submit(request, lambda: operation(request))
        self.window.refresh_state()

    def start_cancellable(
        self,
        kind: RequestKind,
        operation: Callable[[SessionRequest, Callable[[], bool]], object],
        deliver: Delivery,
    ) -> None:
        if self._mutating:
            self.window.show_message("Wait for the file write to finish.")
            return
        self.cancel()
        request = self.window.session.request(kind)
        self._deliveries[request.request_id] = deliver
        self.window.show_message(f"{kind.capitalize()} in progress...")
        self.runner.submit_cancellable(
            request, lambda cancelled: operation(request, cancelled)
        )
        self.window.refresh_state()

    def cancel(self) -> None:
        request = self.window.session.active_request
        if request is None:
            return
        if request.request_id in self._mutating:
            self.window.show_message(
                "A file write cannot be cancelled after it starts."
            )
            return
        self.runner.cancel(request.request_id)
        self.window.session.cancel()
        self.window.show_message(
            "Result discarded. An already-running operation may still be finishing."
        )
        self.window.refresh_state()

    def background(
        self,
        operation: Callable[[SessionRequest], object],
        deliver: Delivery,
    ) -> None:
        session = self.window.session
        request = SessionRequest(
            session.session_id,
            str(uuid4()),
            session.generation,
            "save",
            session.data,
            session.source_path,
        )
        self._background.add(request.request_id)
        self._deliveries[request.request_id] = deliver
        self.runner.submit(request, lambda: operation(request))

    def render(
        self,
        key: str,
        operation: Callable[[SessionRequest], object],
        deliver: Delivery,
    ) -> None:
        previous = self._latest_renders.get(key)
        if previous is not None:
            self.runner.cancel(previous.request_id)
        session = self.window.session
        request = SessionRequest(
            session.session_id,
            str(uuid4()),
            session.generation,
            "render",
            session.data,
            session.source_path,
        )
        self._render_keys[request.request_id] = key
        self._latest_renders[key] = request
        self._deliveries[request.request_id] = deliver
        self.runner.submit(request, lambda: operation(request))

    @Slot(object)
    def _completed(self, completion: TaskCompletion) -> None:
        request = completion.request
        deliver = self._deliveries.pop(request.request_id, None)
        self._mutating.discard(request.request_id)
        self.window.lock_editing(bool(self._mutating))
        render_key = self._render_keys.pop(request.request_id, None)
        if render_key is not None:
            if self._latest_renders.get(render_key) != request:
                return
            self._latest_renders.pop(render_key)
            session = self.window.session
            if (
                completion.cancelled
                or request.session_id != session.session_id
                or request.generation != session.generation
                or self.window.lifecycle.closing
            ):
                return
            if completion.failure is not None:
                self.window.show_error(
                    completion.failure.message,
                    completion.failure.developer_traceback,
                )
            elif deliver is not None:
                self._deliver(deliver, request, completion.outcome)
            return
        if request.request_id in self._background:
            self._background.remove(request.request_id)
            if completion.failure is not None:
                self.window.abort_close()
                self.window.show_error(completion.failure.message)
            elif (
                deliver is not None
                and request.session_id == self.window.session.session_id
            ):
                self._deliver(deliver, request, completion.outcome)
            return
        if not self.window.session.accepts(request) or completion.cancelled:
            return
        if completion.failure is not None:
            self.window.session.cancel()
            if completion.failure.validation_report is not None:
                self.window.diagnostics.set_diagnostics(
                    completion.failure.validation_report.diagnostics
                )
            self.window.abort_close()
            self.window.show_error(
                completion.failure.message,
                completion.failure.developer_traceback,
            )
        elif deliver is not None:
            self._deliver(deliver, request, completion.outcome)
            if self.window.session.active_request == request:
                self.window.session.cancel()
        self.window.refresh_state()

    def _deliver(
        self, deliver: Delivery, request: SessionRequest, outcome: object
    ) -> None:
        self._delivery_depth += 1
        try:
            deliver(request, outcome)
        except Exception:
            self.window.abort_close()
            self.window.show_error(
                "The operation finished, but its result could not be displayed. "
                "Inspect details before retrying.",
                traceback.format_exc(),
            )
        finally:
            self._delivery_depth -= 1
