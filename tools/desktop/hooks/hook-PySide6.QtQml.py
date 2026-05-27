"""Keep QtQml runtime dependencies without unused QML modules or debugging plugins."""

from tools.desktop.qt_runtime import runtime_dependencies

hiddenimports, binaries, datas = runtime_dependencies(__file__)
