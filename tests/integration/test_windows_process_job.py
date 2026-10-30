"""Run the real Windows process-tree supervisor on a native Windows runner."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from tools.desktop.process_groups import run_owned_process

pytestmark = pytest.mark.skipif(os.name != "nt", reason="requires Windows Job Objects")


@pytest.mark.parametrize("leader_stays", (False, True))
def test_windows_job_finishes_helpers_without_touching_other_processes(
    tmp_path: Path, leader_stays: bool
) -> None:
    sleeper = "import time; time.sleep(60)"
    sentinel = subprocess.Popen([sys.executable, "-c", sleeper])
    code = (
        "import subprocess,sys,time; "
        f"subprocess.Popen([sys.executable,'-c',{sleeper!r}]); "
        "print('helper-started',flush=True); "
        + ("time.sleep(60)" if leader_stays else "")
    )
    try:
        result = run_owned_process(
            [sys.executable, "-c", code],
            tmp_path,
            dict(os.environ),
            tmp_path / "job.log",
            timeout=1 if leader_stays else 20,
        )
        assert result.timed_out is leader_stays
        assert result.group_exited_without_cleanup is False
        assert "helper-started" in (tmp_path / "job.log").read_text()
        record = json.loads((tmp_path / "job.result.json").read_text())
        assert record["group_exited"] is True
        assert sentinel.poll() is None
    finally:
        sentinel.kill()
        sentinel.wait(timeout=5)
