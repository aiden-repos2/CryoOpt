"""Disposable diagnostic restart workflow; never use a user's project or store."""

import argparse
import os
import sys
from pathlib import Path
from typing import Literal, NoReturn, cast

from cryoopt.gui.qt_runtime_bootstrap import verify_runtime
from cryoopt.gui.qt_runtime_manifest import QtRuntimeError
from cryoopt.gui.qt_runtime_startup import select_runtime
from tools.desktop.build_inventory import write_json
from tools.desktop.recovery_records import (
    ABRUPT_EXIT,
    expected_draft,
    load_request,
    verify_ready,
)


def _interrupt_prepared_case() -> NoReturn:
    if sys.platform == "win32":
        # Terminate only this diagnostic process. Windows runs DLL cleanup
        # during _exit, which can tear down Qt while its workers are active.
        os.kill(os.getpid(), ABRUPT_EXIT)
    os._exit(ABRUPT_EXIT)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("prepare", "recover"), required=True)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--token", required=True)
    parser.add_argument("--qt-runtime-manifest", type=Path)
    arguments = parser.parse_args(argv)
    request = load_request(arguments.directory, arguments.token)
    frozen = bool(getattr(sys, "frozen", False))
    prepared = None
    if arguments.phase == "prepare":
        if {item.name for item in request.directory.iterdir()} != {
            "request.json",
            "project.json",
        }:
            raise ValueError("Preparation requires a fresh disposable case")
    else:
        prepared = verify_ready(request, frozen=frozen)
        if (
            request.directory / "recovered.json"
        ).exists() or request.destination.exists():
            raise ValueError(
                "Recovery output already exists; preserve the earlier evidence"
            )
    expected = expected_draft(request.case)
    runtime = None
    try:
        runtime = select_runtime(arguments.qt_runtime_manifest)
        from PySide6.QtCore import QCoreApplication, Qt
        from PySide6.QtWidgets import QApplication

        if runtime is not None:
            verify_runtime(runtime)
    except QtRuntimeError as error:
        print(f"Qt runtime selection failed: {error}", file=sys.stderr)
        return 2
    except ImportError as error:
        print(f"Desktop startup failed: {error}", file=sys.stderr)
        return 2
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs)
    application = QApplication([])
    application.setQuitOnLastWindowClosed(False)
    application.setApplicationName("CryoOpt recovery verification")
    try:
        if runtime is not None:
            verify_runtime(runtime, after_application=True)
        from tools.desktop.recovery_workflow import RecoveryWorkflow

        if runtime is not None:
            verify_runtime(runtime, after_application=True, desktop=True)
    except QtRuntimeError as error:
        application.quit()
        print(f"Qt runtime selection failed: {error}", file=sys.stderr)
        return 2
    except ImportError as error:
        application.quit()
        print(f"Desktop startup failed: {error}", file=sys.stderr)
        return 2
    workflow = RecoveryWorkflow(
        application,
        request,
        cast(Literal["prepare", "recover"], arguments.phase),
        expected,
        prepared,
    )

    def finish(status: int) -> None:
        if (
            arguments.phase == "prepare"
            and status == ABRUPT_EXIT
            and workflow.abrupt_ready
        ):
            _interrupt_prepared_case()
        application.exit(status)

    workflow.finished.connect(finish)
    status = application.exec()
    filename = (
        "prepare-failure.json" if arguments.phase == "prepare" else "recovered.json"
    )
    write_json(request.directory / filename, workflow.report)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
