"""Import/help checks deny Qt imports rather than relying on a GUI environment."""

import subprocess
import sys

import pytest

from cryoopt.version import RELEASE_NAME, __version__


@pytest.mark.parametrize(
    ("entry", "mode"),
    [
        ("cryoopt.gui.app", "import"),
        ("cryoopt.gui.app", "--version"),
        ("cryoopt.gui.app", "--help"),
        ("cryoopt.cli.app", "--version"),
        ("cryoopt.cli.app", "--help"),
        ("tools.desktop.smoke_runtime", "import"),
        ("tools.desktop.smoke_runtime", "--help"),
        ("tools.desktop.recovery_runtime", "import"),
        ("tools.desktop.recovery_runtime", "--help"),
    ],
)
def test_headless_entry_import_and_parser_paths_never_request_qt(
    entry: str, mode: str
) -> None:
    script = """
import builtins
import importlib
import sys

original_import = builtins.__import__
def no_qt(name, *args, **kwargs):
    assert name.split('.')[0] not in {'PySide6', 'shiboken6'}, name
    return original_import(name, *args, **kwargs)
builtins.__import__ = no_qt

import cryoopt
from cryoopt import analyze_project_file, validate_project_file
from cryoopt.gui import qt_runtime_bootstrap, qt_runtime_manifest, qt_runtime_startup
module_name, mode = sys.argv[1:]
entry = importlib.import_module(module_name)
if mode != 'import':
    try:
        if module_name == 'cryoopt.gui.app':
            sys.argv = ['cryoopt-desktop', mode]
            entry.main()
        else:
            entry.main([mode])
    except SystemExit as error:
        assert error.code == 0
    else:
        raise AssertionError('parser did not stop before Qt import')
assert not any(name.split('.')[0] in {'PySide6', 'shiboken6'} for name in sys.modules)
assert 'cryoopt.gui.main_window' not in sys.modules
assert 'tools.desktop.smoke_workflow' not in sys.modules
assert 'tools.desktop.recovery_workflow' not in sys.modules
"""
    result = subprocess.run(
        [sys.executable, "-B", "-c", script, entry, mode],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    if mode == "--version":
        assert result.stdout.strip() == f"CryoOpt Alpha v{__version__}"
    elif mode == "--help" and entry.startswith("cryoopt."):
        assert RELEASE_NAME in result.stdout
