"""Optional desktop launcher, independent of the calculation package."""

import argparse
import sys
from pathlib import Path

from cryoopt.gui.qt_runtime_bootstrap import verify_runtime
from cryoopt.gui.qt_runtime_manifest import QtRuntimeError
from cryoopt.gui.qt_runtime_startup import select_runtime
from cryoopt.version import RELEASE_NAME, __version__


def main() -> int:
    parser = argparse.ArgumentParser(
        description=f"Open a project or a local draft in {RELEASE_NAME}."
    )
    parser.add_argument("project", nargs="?", help="Project JSON or local .cryodraft")
    parser.add_argument("--version", action="version", version=RELEASE_NAME)
    runtime_options = parser.add_mutually_exclusive_group()
    runtime_options.add_argument(
        "--cocoa-plugin-manifest",
        type=Path,
        help="Explicit matched macOS ARM64 Cocoa plugin manifest (source/pip only)",
    )
    runtime_options.add_argument(
        "--qt-runtime-manifest",
        type=Path,
        help="Explicit private macOS ARM64 Qt runtime manifest",
    )
    arguments = parser.parse_args()
    runtime = None
    try:
        runtime = select_runtime(
            arguments.qt_runtime_manifest,
            cocoa_plugin_path=arguments.cocoa_plugin_manifest,
        )
        from PySide6.QtCore import QCoreApplication, QStandardPaths, Qt, QTimer
        from PySide6.QtWidgets import QApplication

        if runtime is not None:
            verify_runtime(runtime)
    except QtRuntimeError as error:
        print(f"Qt runtime selection failed: {error}", file=sys.stderr)
        return 2
    except ImportError:
        print(
            "Desktop support is optional. "
            "Install it with: pip install 'cryoopt[desktop]'",
            file=sys.stderr,
        )
        return 2
    selection = None
    if arguments.cocoa_plugin_manifest is not None:
        from cryoopt.gui.cocoa_manifest import CocoaOverrideError
        from cryoopt.gui.cocoa_runtime import prepare_cocoa_plugin

        try:
            selection = prepare_cocoa_plugin(arguments.cocoa_plugin_manifest)
        except CocoaOverrideError as error:
            print(f"Cocoa plugin selection failed: {error}", file=sys.stderr)
            return 2
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    application = QApplication(sys.argv[:1])
    if selection is not None:
        from cryoopt.gui.cocoa_runtime import restore_cocoa_paths, verify_cocoa_plugin

        try:
            verify_cocoa_plugin(selection)
        except CocoaOverrideError as error:
            application.quit()
            restore_cocoa_paths(selection)
            print(f"Cocoa plugin selection failed: {error}", file=sys.stderr)
            return 2
    application.setApplicationName("CryoOpt")
    application.setOrganizationName("CryoOpt")
    application.setApplicationVersion(__version__)
    try:
        if runtime is not None:
            verify_runtime(runtime, after_application=True)
        from cryoopt.gui.main_window import MainWindow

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

    data = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.AppLocalDataLocation
    )
    window = MainWindow(Path(data) / "recovery")
    window.show()
    if arguments.project:
        QTimer.singleShot(
            0, lambda: window.project_actions.open_path(arguments.project)
        )
    else:
        QTimer.singleShot(0, window.recovery.inspect)
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
