import json
import os
import sys
from pathlib import Path

import pytest
from tools.desktop.process_groups import run_owned_process
from tools.desktop.recovery_records import (
    ABRUPT_EXIT,
    CASES,
    RecoveryCase,
    RecoveryRequest,
    check_source,
    expected_draft,
    setup_case,
    verify_ready,
)
from tools.desktop.recovery_results import dialog_actions, verify_recovered

from cryoopt.gui.recovery_store import read_recovery


def _run(request: RecoveryRequest, phase: str, log: Path) -> tuple[int, int]:
    root = Path(__file__).resolve().parents[2]
    environment = os.environ.copy()
    environment["QT_QPA_PLATFORM"] = "offscreen"
    environment["PYTHONPATH"] = os.pathsep.join((str(root / "src"), str(root)))
    executable = sys.executable
    if os.name == "nt" and sys.prefix != sys.base_prefix:
        # The Windows venv redirector starts a child with a different PID.
        # Launch the same interpreter directly so recovery can verify its PID.
        environment["__PYVENV_LAUNCHER__"] = sys.executable
        executable = sys._base_executable
    command = [
        executable,
        "-m",
        "tools.desktop.recovery_runtime",
        "--phase",
        phase,
        "--directory",
        str(request.directory),
        "--token",
        request.token,
    ]
    result = run_owned_process(command, root, environment, log, timeout=65)
    assert not result.timed_out and result.group_exited_without_cleanup
    return result.returncode, result.pid


@pytest.mark.parametrize("case", CASES)
def test_real_offscreen_restart_cancel_recover_and_explicit_save(
    tmp_path: Path, case: RecoveryCase
) -> None:
    request = setup_case(tmp_path / case, case)
    original = request.project.read_bytes()
    log = tmp_path / "prepare.log"
    status, pid = _run(request, "prepare", log)
    assert status == ABRUPT_EXIT, log.read_text()
    prepared = verify_ready(request, frozen=False, pid=pid)
    recovery = Path(str(prepared["recovery_path"]))
    assert read_recovery(recovery).data == expected_draft(case)
    assert not request.destination.exists()
    assert not (request.directory / "recovered.json").exists()
    assert request.project.read_bytes() == original
    log = tmp_path / "recover.log"
    status, pid = _run(request, "recover", log)
    assert status == 0, log.read_text()
    outcome = verify_recovered(request, prepared, frozen=False, pid=pid)
    assert outcome["dialog_actions"] == dialog_actions(request)
    assert outcome["qt_platform"] == "offscreen"
    assert request.project.read_bytes() == original
    assert recovery.exists() == (case == "invalid-text")
    if case == "invalid-text":
        assert b"1e-" in read_recovery(request.destination).data


def test_false_readiness_fails_before_opening_recovery_widgets(tmp_path: Path) -> None:
    request = setup_case(tmp_path / "invalid", "invalid-text")
    prepared = request.directory / "prepared.json"
    prepared.write_text(json.dumps({"status": "ready-for-abrupt-exit", "pid": 1}))
    original = prepared.read_bytes()
    log = tmp_path / "failure.log"
    status, _ = _run(request, "recover", log)
    assert status != 0
    assert "Invalid recovery readiness identity" in log.read_text()
    assert prepared.read_bytes() == original
    assert not request.destination.exists()
    check_source(request)
