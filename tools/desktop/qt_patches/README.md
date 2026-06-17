# Qt accessibility on macOS

These optional Qt 6.11.2 patches address native accessibility problems on
Apple Silicon. The standard Python and desktop builds work without a patched
SDK. For a custom build, download the
[QtBase source archive](https://download.qt.io/archive/qt/6.11/6.11.2/submodules/qtbase-everywhere-src-6.11.2.tar.xz)
from Qt. Use a new directory and leave the installed PySide package intact.

See `CMakeLists.txt` for the macOS deployment target and required Qt components. Pass the absolute path to the patched source as `QTBASE_SOURCE` when configuring CMake.
