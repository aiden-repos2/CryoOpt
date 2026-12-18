"""Exercise Qt's actual path API without loading Cocoa or a repair binary."""

import os
import subprocess
import sys

from tests.unit._cocoa_fixture import CocoaFixture
from tests.unit._cocoa_fixture import cocoa_fixture as cocoa_fixture


def test_real_qt_path_prepend_and_wrong_platform_fail_closed_offscreen(
    cocoa_fixture: CocoaFixture,
) -> None:
    script = """
import sys
from pathlib import Path
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication
from cryoopt.gui import cocoa_runtime as runtime
runtime._check_target = lambda: None
runtime._check_active_providers = lambda manifest: None
original = QCoreApplication.libraryPaths()
selection = runtime.prepare_cocoa_plugin(Path(sys.argv[1]))
assert QCoreApplication.libraryPaths()[0] == selection.manifest.plugin_root.as_posix()
app = QApplication([])
assert app.platformName() == 'offscreen'
try:
    runtime.verify_cocoa_plugin(selection)
except runtime.CocoaOverrideError as error:
    assert 'not initialized' in str(error)
else:
    raise AssertionError('Wrong platform was accepted')
runtime.restore_cocoa_paths(selection)
assert QCoreApplication.libraryPaths() == original
app.quit()
"""
    result = subprocess.run(
        [sys.executable, "-B", "-c", script, str(cocoa_fixture.path)],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
