"""Pure draft history and generation checks; no widgets or calculations."""

import json
from uuid import uuid4

from cryoopt.application.diff_execution import DiffExecution
from cryoopt.application.optimization_workflow import OptimizationStudy
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.validation import ValidationReport, ValidationStatus
from cryoopt.gui.session_requests import RequestKind, SessionRequest
from cryoopt.io.project_json import load_project_json
from cryoopt.json_types import JsonValue


def draft_bytes(draft: dict[str, JsonValue]) -> bytes:
    data = json.dumps(
        draft, ensure_ascii=False, sort_keys=True, allow_nan=False
    ).encode()
    load_project_json(data)
    return data


class ProjectSession:
    def __init__(
        self,
        draft: dict[str, JsonValue],
        *,
        history_limit: int = 100,
        history_bytes: int = 64 * 1024 * 1024,
    ) -> None:
        if history_limit < 1 or history_bytes < 1:
            raise ValueError("history limits must be positive")
        self.session_id = str(uuid4())
        self.generation = 0
        self.source_path: str | None = None
        self.source_hash: str | None = None
        self._data = draft_bytes(draft)
        self._saved: bytes | None = self._data
        self._undo: list[bytes] = []
        self._redo: list[bytes] = []
        self._history_limit = history_limit
        self._history_bytes = history_bytes
        self.active_request: SessionRequest | None = None
        self.result: (
            AnalysisRun | DiffExecution | OptimizationStudy | ValidationReport | None
        ) = None
        self.result_generation: int | None = None
        self.validation: ValidationReport | None = None
        self.validation_generation: int | None = None
        self.last_valid_report: ValidationReport | None = None

    @property
    def draft(self) -> dict[str, JsonValue]:
        return load_project_json(self._data)

    @property
    def data(self) -> bytes:
        return self._data

    @property
    def dirty(self) -> bool:
        return self._data != self._saved

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    @property
    def result_current(self) -> bool:
        return self.result is not None and self.result_generation == self.generation

    @property
    def validation_current(self) -> bool:
        return (
            self.validation is not None
            and self.validation_generation == self.generation
        )

    def edit(self, draft: dict[str, JsonValue]) -> bool:
        data = draft_bytes(draft)
        if data == self._data:
            return False
        self._undo.append(self._data)
        self._redo.clear()
        self._replace(data)
        return True

    def undo(self) -> bool:
        if not self._undo:
            return False
        self._redo.append(self._data)
        self._replace(self._undo.pop())
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._undo.append(self._data)
        self._replace(self._redo.pop())
        return True

    def request(self, kind: RequestKind) -> SessionRequest:
        request = SessionRequest(
            self.session_id,
            str(uuid4()),
            self.generation,
            kind,
            self._data,
            self.source_path,
        )
        self.active_request = request
        return request

    def cancel(self) -> None:
        self.active_request = None

    def accepts(self, request: SessionRequest) -> bool:
        return (
            request == self.active_request
            and request.session_id == self.session_id
            and request.generation == self.generation
        )

    def finish(self, request: SessionRequest, outcome: object) -> bool:
        if not self.accepts(request):
            return False
        self.active_request = None
        if request.kind == "validate":
            if not isinstance(outcome, ValidationReport):
                raise TypeError("validation requests require a validation report")
            self.validation, self.validation_generation = outcome, self.generation
            if outcome.status is ValidationStatus.VALID:
                self.last_valid_report = outcome
        elif request.kind in {"analyze", "compare", "optimize"}:
            if not isinstance(
                outcome,
                (AnalysisRun, DiffExecution, OptimizationStudy, ValidationReport),
            ):
                raise TypeError(
                    "analysis requests require an immutable service outcome"
                )
            self.result, self.result_generation = outcome, self.generation
        return True

    def mark_saved(self, data: bytes, path: str, source_hash: str) -> None:
        self._saved = draft_bytes(load_project_json(data))
        self.source_path, self.source_hash = path, source_hash

    def mark_recovered(self, path: str | None, source_hash: str | None) -> None:
        self._saved = None
        self.source_path, self.source_hash = path, source_hash

    def _replace(self, data: bytes) -> None:
        self._data = data
        self.generation += 1
        self.cancel()
        while len(self._undo) + len(self._redo) > self._history_limit or (
            sum(map(len, self._undo)) + sum(map(len, self._redo)) > self._history_bytes
        ):
            (self._undo if self._undo else self._redo).pop(0)
