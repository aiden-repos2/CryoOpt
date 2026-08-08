# Build QtBase with the CryoOpt patches

Use a macOS ARM64 toolchain, CMake and Ninja. From the repository root,
set `ARCHIVE` to the [QtBase 6.11.2 archive](https://download.qt.io/archive/qt/6.11/6.11.2/submodules/qtbase-everywhere-src-6.11.2.tar.xz).
Set `WORK` to a new absolute directory and set `CMAKE` and `NINJA` to your
tool executables. If using a source kit from `tools.desktop.qtbase_source_kit`,
use its archive and set `PATCHES` to the kit's `patch-project` directory.

```sh
(
set -eu
PATCHES="${PATCHES:-$PWD/tools/desktop/qt_patches}"
: "${ARCHIVE:?Set the Qt archive path}" "${WORK:?Set a fresh absolute work path}"
: "${CMAKE:?Set the existing cmake path}" "${NINJA:?Set the existing ninja path}"
mkdir "$WORK"
tar -xJf "$ARCHIVE" -C "$WORK"
SRC="$WORK/qtbase-everywhere-src-6.11.2"
for name in \
  qt-6.11.2-cocoa-borrowed-id.patch \
  qt-6.11.2-tree-read-mapping.patch \
  qt-6.11.2-tree-cache-identity.patch \
  qt-6.11.2-tree-selection-actions.patch \
  qt-6.11.2-tree-selection-events.patch \
  qt-6.11.2-cocoa-tree-parent.patch \
  qt-6.11.2-table-cache-lifetime.patch
do
  patch --batch --forward -F 0 -p1 -d "$SRC" \
    -i "$PATCHES/$name" || exit 1
done
"$CMAKE" -S "$SRC" -B "$WORK/qtbase" -G Ninja \
  -DCMAKE_MAKE_PROGRAM="$NINJA" -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_OSX_ARCHITECTURES=arm64 -DCMAKE_OSX_DEPLOYMENT_TARGET=13.0 \
  -DCMAKE_OSX_SYSROOT=macosx -DCMAKE_INSTALL_PREFIX="$WORK/prefix" \
  -DCMAKE_C_FLAGS_RELEASE='-DNDEBUG -O2' \
  -DCMAKE_CXX_FLAGS_RELEASE='-DNDEBUG -O2' \
  -DCMAKE_OBJC_FLAGS_RELEASE='-DNDEBUG -O2' \
  -DCMAKE_OBJCXX_FLAGS_RELEASE='-DNDEBUG -O2' \
  -DQT_BUILD_TESTS=OFF -DQT_BUILD_EXAMPLES=OFF
"$CMAKE" --build "$WORK/qtbase" \
  --target Widgets QOffscreenIntegrationPlugin --parallel 4
"$CMAKE" -S "$PATCHES" -B "$WORK/cocoa" -G Ninja \
  -DCMAKE_MAKE_PROGRAM="$NINJA" -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_OSX_ARCHITECTURES=arm64 -DCMAKE_OSX_DEPLOYMENT_TARGET=13.0 \
  -DCMAKE_CXX_FLAGS_RELEASE='-O3 -DNDEBUG' \
  -DCMAKE_OBJCXX_FLAGS_RELEASE='-O3 -DNDEBUG' \
  -DCMAKE_PREFIX_PATH="$WORK/qtbase" -DQTBASE_SOURCE="$SRC" \
  -DCRYOOPT_COCOA_REPAIR=tree-parent
"$CMAKE" --build "$WORK/cocoa" --target CryoOptCocoaPlugin --parallel 4
)
```
