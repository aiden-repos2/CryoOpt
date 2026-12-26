"""Strict JSON boundaries for versioned optimization inputs and results."""

import json
import os
import tempfile
from contextlib import suppress
from pathlib import Path

from cryoopt.contracts.optimization_problem import OptimizationProblem
from cryoopt.contracts.optimization_result import OptimizationResult
from cryoopt.contracts.result_serialization import result_json_payload
from cryoopt.io.optimization_integrity import verify_optimization_result
from cryoopt.io.project_json import ProjectJsonError, load_project_json
from cryoopt.json_types import JsonValue
from cryoopt.validation_limits import MAX_PROJECT_BYTES


class OptimizationJsonError(ValueError):
    """An optimization document is malformed or fails its saved identity."""


def optimization_problem_json(problem: OptimizationProblem) -> bytes:
    return _encode(problem.model_dump(mode="json", exclude_none=True))


def optimization_result_json(
    problem: OptimizationProblem, result: OptimizationResult
) -> bytes:
    verify_optimization_result(problem, result)
    return _encode(result_json_payload(result))


def load_optimization_problem(data: bytes) -> OptimizationProblem:
    _strict_document(data)
    try:
        return OptimizationProblem.model_validate_json(data, strict=True)
    except (RecursionError, ValueError) as exc:
        raise OptimizationJsonError("optimization problem schema is invalid") from exc


def load_optimization_result(
    data: bytes, problem: OptimizationProblem
) -> OptimizationResult:
    _strict_document(data)
    try:
        result = OptimizationResult.model_validate_json(data, strict=True)
        verify_optimization_result(problem, result)
    except (RecursionError, ValueError) as exc:
        raise OptimizationJsonError("optimization result integrity is invalid") from exc
    return result


def read_optimization_problem(path: str | Path) -> OptimizationProblem:
    return load_optimization_problem(_read(path))


def read_optimization_result(
    path: str | Path, problem: OptimizationProblem
) -> OptimizationResult:
    return load_optimization_result(_read(path), problem)


def write_optimization_problem(
    path: str | Path, problem: OptimizationProblem
) -> None:
    _atomic_write(path, optimization_problem_json(problem))


def write_optimization_result(
    path: str | Path, problem: OptimizationProblem, result: OptimizationResult
) -> None:
    _atomic_write(path, optimization_result_json(problem, result))


def _encode(payload: dict[str, JsonValue]) -> bytes:
    text = json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True)
    data = (text + "\n").encode()
    _strict_document(data)
    return data


def _strict_document(data: bytes) -> None:
    try:
        load_project_json(data)
    except ProjectJsonError as exc:
        raise OptimizationJsonError(str(exc)) from exc


def _read(path: str | Path) -> bytes:
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_PROJECT_BYTES + 1)
    if len(data) > MAX_PROJECT_BYTES:
        raise OptimizationJsonError("optimization document exceeds the size limit")
    return data


def _atomic_write(path: str | Path, data: bytes) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", dir=destination.parent
    )
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, destination)
    except BaseException:
        with suppress(FileNotFoundError):
            os.unlink(temporary_name)
        raise
