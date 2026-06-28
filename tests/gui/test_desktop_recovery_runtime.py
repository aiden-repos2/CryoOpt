import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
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
from tools.desktop.verify_recovery import _stop_group

from cryoopt.gui.recovery_store import read_recovery


def _run(request: RecoveryRequest, phase: str, log: Path) -> tuple[int, int]:
    root = Path(__file__).resolve().parents[2]
    environment = os.environ.copy()
    environment["QT_QPA_PLATFORM"] = "offscreen"
    environment["PYTHONPATH"] = os.pathsep.join((str(root / "src"), str(root)))
    command = [
        sys.executable,
        "-m",
        "tools.desktop.recovery_runtime",
        "--phase",
        phase,
        "--directory",
        str(request.directory),
        "--token",
        request.token,
    ]
    with log.open("xb") as stream:
        process = subprocess.Popen(
            command,
            cwd=root,
            env=environment,
            stdout=stream,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            status = process.wait(timeout=65)
        finally:
            _stop_group(process)
    return status, process.pid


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
