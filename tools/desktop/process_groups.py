"""Bounded supervision of the process tree created for one diagnostic."""

import json
import os
import signal
import subprocess
import time
from contextlib import suppress
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from tools.desktop.windows_job import CREATE_SUSPENDED, WindowsJob

_WINDOWS_JOBS: dict[subprocess.Popen[bytes], WindowsJob] = {}


def write_json(path: Path, payload: object) -> None:
    """Keep bootstrap diagnostics usable before package dependencies exist."""
    with path.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, indent=2, sort_keys=True)
        stream.write("\n")


def _windows_job(process: subprocess.Popen[bytes]) -> WindowsJob:
    try:
        return _WINDOWS_JOBS[process]
    except KeyError as error:
        raise ProcessCleanupError(
            "Process has no owned Windows diagnostic job"
        ) from error


class ProcessCleanupError(RuntimeError):
    """The owned group may still use its workspace; retain that workspace."""


@dataclass(frozen=True)
class ProcessExit:
    pid: int
    returncode: int
    timed_out: bool = False
    group_exited_without_cleanup: bool = True


def wait_group_exit(process: subprocess.Popen[bytes], timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while True:
        process.poll()
        if os.name == "nt":
            if _windows_job(process).empty():
                return True
        else:
            try:
                os.killpg(process.pid, 0)
            except ProcessLookupError:
                return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.02)


def stop_group(process: subprocess.Popen[bytes]) -> None:
    if wait_group_exit(process, timeout=0):
        return
    if os.name == "nt":
        _windows_job(process).terminate()
        if wait_group_exit(process, timeout=5):
            return
        raise ProcessCleanupError("Owned Windows diagnostic job did not exit")
    for action in (signal.SIGTERM, signal.SIGKILL):
        with suppress(ProcessLookupError):
            os.killpg(process.pid, action)
        if wait_group_exit(process, timeout=5):
            return
    raise ProcessCleanupError(
        "Owned diagnostic process group did not exit after termination"
    )


def _finish_group(process: subprocess.Popen[bytes]) -> int:
    try:
        stop_group(process)
        status = process.wait(timeout=5)
        if not wait_group_exit(process, timeout=1):
            raise ProcessCleanupError("Owned process group exit is unconfirmed")
        return status
    except PermissionError:
        raise
    except Exception as error:
        raise ProcessCleanupError(f"Owned process cleanup failed: {error}") from error


def run_owned_process(
    command: list[str],
    workspace: Path,
    environment: dict[str, str],
    log_path: Path,
    *,
    timeout: float,
) -> ProcessExit:
    if os.name not in {"posix", "nt"}:
        raise RuntimeError(
            "Owned desktop process supervision requires POSIX or Windows"
        )
    record: dict[str, object] = {
        "command": command,
        "cwd": str(workspace),
        "timeout_seconds": timeout,
        "started_utc": datetime.now(UTC).isoformat(),
        "status": "failed",
    }
    process: subprocess.Popen[bytes] | None = None
    job: WindowsJob | None = None
    group_exited, cleanup_attempted = True, False
    failure: BaseException | None = None
    try:
        write_json(log_path.with_suffix(".command.json"), command)
        with log_path.open("xb") as log:
            if os.name == "nt":
                job = WindowsJob()
            process = subprocess.Popen(
                command,
                cwd=workspace,
                env=environment,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=job is None,
                **({"creationflags": CREATE_SUSPENDED} if job else {}),
            )
            group_exited = False
            record["pid"] = process.pid
            if job is not None:
                _WINDOWS_JOBS[process] = job
                try:
                    write_json(
                        log_path.with_suffix(".process.json"), {"pid": process.pid}
                    )
                    job.attach_and_resume(process)
                except BaseException:
                    # Our own child is still suspended if assignment failed.
                    process.kill()
                    process.wait(timeout=5)
                    group_exited = job.empty()
                    raise
            else:
                write_json(log_path.with_suffix(".process.json"), {"pid": process.pid})
            timed_out, natural = False, False
            try:
                status = process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                status = -1
            record.update(
                returncode=status,
                timed_out=timed_out,
                group_exited_without_cleanup=False,
            )
            if not timed_out:
                natural = wait_group_exit(process, timeout=5)
                group_exited = natural
            record["group_exited_without_cleanup"] = natural
            if not group_exited:
                cleanup_attempted = True
                status = _finish_group(process)
                group_exited = True
            outcome = ProcessExit(process.pid, status, timed_out, natural)
            record.update(asdict(outcome))
            record["status"] = "completed" if natural and not timed_out else "failed"
            return outcome
    except BaseException as error:
        failure = error
        record["error"] = f"{type(error).__name__}: {error}"
        # Stop if the OS denies permission to signal this process group.
        if (
            process is not None
            and not group_exited
            and not cleanup_attempted
            and not isinstance(error, PermissionError)
        ):
            cleanup_attempted = True
            try:
                record["cleanup_returncode"] = _finish_group(process)
                group_exited = True
            except BaseException as cleanup_error:
                failure = cleanup_error
                record["cleanup_error"] = (
                    f"{type(cleanup_error).__name__}: {cleanup_error}"
                )
                raise cleanup_error from error
        raise
    finally:
        close_error: BaseException | None = None
        if job is not None:
            if process is not None:
                _WINDOWS_JOBS.pop(process, None)
            try:
                job.close()
            except BaseException as error:
                record.update(status="failed", handle_close_error=str(error))
                if failure is None:
                    close_error = error
                else:
                    failure.add_note(f"Could not close diagnostic job: {error}")
        record.update(
            group_exited=group_exited,
            cleanup_attempted=cleanup_attempted,
            finished_utc=datetime.now(UTC).isoformat(),
        )
        try:
            write_json(log_path.with_suffix(".result.json"), record)
        except Exception as recording_error:
            original = failure or close_error
            if original is None:
                raise
            original.add_note(f"Could not record terminal outcome: {recording_error}")
        if close_error is not None:
            raise close_error
