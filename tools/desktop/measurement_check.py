"""Check both measurement workflows and export a diff in the installed app."""

import argparse
import json
import sys
import traceback
from pathlib import Path

from cryoopt.gui.qt_runtime_bootstrap import verify_runtime
from cryoopt.gui.qt_runtime_startup import select_runtime


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--qt-runtime-manifest", type=Path)
    args = parser.parse_args(argv)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    report: dict[str, object] = {
        "frozen": bool(getattr(sys, "frozen", False)),
        "passed": False,
    }
    try:
        runtime = select_runtime(args.qt_runtime_manifest)
        from PySide6.QtCore import QCoreApplication, Qt
        from PySide6.QtWidgets import QApplication

        if runtime is not None:
            verify_runtime(runtime)
        QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
        QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs)
        app = QApplication([])
        app.setQuitOnLastWindowClosed(False)
        app.setApplicationName("CryoOpt measurement check")
        from tools.desktop.measurement_workflow import exercise

        if runtime is not None:
            verify_runtime(runtime, after_application=True, desktop=True)
        report.update(exercise(app, output))
        report["passed"] = True
    except Exception:
        report["failure"] = traceback.format_exc()
    with (output / "measurement-check.json").open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
