"""Optional desktop launcher, independent of the calculation package."""

import argparse
import sys
from pathlib import Path

from cryoopt.version import __version__


def main() -> int:
    parser = argparse.ArgumentParser(description="CryoOpt experimental desktop")
    parser.add_argument("project", nargs="?", help="Project JSON or local .cryodraft")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "--cocoa-plugin-manifest",
        type=Path,
        help="Explicit matched macOS ARM64 Cocoa plugin manifest (source/pip only)",
    )
    arguments = parser.parse_args()
    try:
        from PySide6.QtCore import QCoreApplication, QStandardPaths, Qt, QTimer
        from PySide6.QtWidgets import QApplication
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
    from cryoopt.gui.main_window import MainWindow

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
