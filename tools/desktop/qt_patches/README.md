# Qt accessibility on macOS

These optional Qt 6.11.2 patches address native accessibility problems on
Apple Silicon. The standard Python and desktop builds work without a patched
SDK. For a custom build, download the
[QtBase source archive](https://download.qt.io/archive/qt/6.11/6.11.2/submodules/qtbase-everywhere-src-6.11.2.tar.xz)
from Qt. Use a new directory and leave the installed PySide package intact.

Follow the [build recipe](REBUILD_KIT.md) to apply the patches in order, build QtWidgets and compile the Cocoa plugin. Build the test programs with `"$CMAKE" --build "$WORK/cocoa"`. Run the resulting binaries individually from that directory. Use a native macOS display for Cocoa tests.
