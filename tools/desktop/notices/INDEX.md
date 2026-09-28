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
