"""Mandatory selection before PyInstaller's unchanged PySide runtime hook."""

from cryoopt.gui.qt_runtime_startup import prepare_frozen_runtime

prepare_frozen_runtime()
