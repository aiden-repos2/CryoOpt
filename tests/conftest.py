import os
from collections.abc import Generator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REFERENCE_PROJECT = ROOT / "examples/first_slice/project.json"


@pytest.fixture
def reference_bytes() -> bytes:
    return REFERENCE_PROJECT.read_bytes()


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    call: pytest.CallInfo[None],
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    """Skip only test-created symlinks denied by Windows privilege policy."""
    report = yield
    error = call.excinfo
    if (
        os.name == "nt"
        and report.failed
        and error is not None
        and isinstance(error.value, OSError)
        and getattr(error.value, "winerror", None) == 1314
        and len(error.traceback) >= 2
        and error.traceback[-1].frame.code.raw is Path.symlink_to.__code__
        and error.traceback[-2].path.is_relative_to(ROOT / "tests")
    ):
        caller = error.traceback[-2]
        report.outcome = "skipped"
        report.longrepr = (
            str(caller.path),
            caller.lineno + 1,
            "Skipped: Windows did not grant symlink creation (WinError 1314)",
        )
    return report
