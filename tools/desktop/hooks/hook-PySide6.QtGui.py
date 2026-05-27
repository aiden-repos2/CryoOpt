"""Retain native QtGui plugins without the optional QML virtual keyboard."""

from tools.desktop.qt_runtime import runtime_dependencies

hiddenimports, binaries, datas = runtime_dependencies(__file__)
