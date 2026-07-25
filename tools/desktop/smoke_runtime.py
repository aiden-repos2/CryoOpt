"""Launch the real desktop check after optional private-runtime selection."""

import argparse
import json
import sys
from pathlib import Path

from cryoopt.gui.qt_runtime_bootstrap import prepare_runtime, verify_runtime
from cryoopt.gui.qt_runtime_manifest import QtRuntimeError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--project", type=Path, help="Reopen this existing project unchanged"
    )
    parser.add_argument("--qt-runtime-manifest", type=Path)
    arguments = parser.parse_args(argv)
    runtime = None
    try:
        if arguments.qt_runtime_manifest is not None:
            runtime = prepare_runtime(arguments.qt_runtime_manifest)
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
    output = arguments.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    application = QApplication([])
    application.setQuitOnLastWindowClosed(False)
    application.setApplicationName("CryoOpt bundle verification")
    try:
        if runtime is not None:
            verify_runtime(runtime, after_application=True)
        from tools.desktop.smoke_workflow import SmokeWorkflow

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
    workflow = SmokeWorkflow(application, output, arguments.project)
    status = application.exec()
    with (output / "smoke.json").open("x", encoding="utf-8") as stream:
        json.dump(workflow.report, stream, indent=2)
        stream.write("\n")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
