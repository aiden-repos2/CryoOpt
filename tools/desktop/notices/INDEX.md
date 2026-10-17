# CryoOpt third-party notices

CryoOpt is licensed under BSD-3-Clause; see the project `LICENSE` file. This
index points to the notices collected for a particular desktop build. It does
not change the licenses of Python, Qt, Chromium, PDFium or other components.

The build records Python package licenses in package-named folders,
interpreter and packager notices under `runtime/`, and native-library records
in platform folders. Exact contents depend on the build; inspect its
`bundle-files.json` and notice inventories together.

**Redistribution status: incomplete.** Verify the actual bundled libraries
and their corresponding notices, patches, sources and replacement instructions.
The absence of the Qt PDF plugin does not exclude PDFium in WebEngine.

For component terms see the
[Qt WebEngine licensing guide](https://doc.qt.io/qt-6/qtwebengine-licensing.html),
[Qt PDF licensing guide](https://doc.qt.io/qt-6/qtpdf-licensing.html), and
[Qt LGPL obligations guide](https://www.qt.io/development/open-source-lgpl-obligations).
These are starting points, not a claim that an upstream archive matches the
shipped binaries. The exact source location, patches, build inputs and a way
to replace applicable libraries must be recorded for the distributed package.

Qt publishes [WebEngine 6.11.2 source](https://download.qt.io/archive/qt/6.11/6.11.2/submodules/qtwebengine-everywhere-src-6.11.2.tar.xz.mirrorlist)
and [PySide/Shiboken 6.11.2 source](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.11.2-src/pyside-setup-everywhere-src-6.11.2.tar.xz.mirrorlist).
Their relationship to this app's exact
wheel-derived binaries has not been established.
If the build included the pinned PySide archive, `pyside-source/inventory.json`
records the selected copied texts and still marks binary-source matching as
unverified.
If the build included the pinned WebEngine archive,
`webengine-source/inventory.json` identifies the selected unchanged source
texts and any supplied conservative credits. It records partial coverage and
unverified binary/source matching; the full source archive is not bundled.
New collections also preserve a bounded Rust source-notice supplement with
raw crate metadata and all resolved license references. Its conservative
source-tree scope is explicit; it is not the vendor's exact dependency graph.
