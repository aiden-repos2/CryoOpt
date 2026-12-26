# CryoOpt third-party notices

CryoOpt uses the BSD 3-Clause License. Its text is in the `cryoopt/` folder.

The Windows and macOS alphas use Qt, PySide6 and Shiboken6 under the GNU Lesser General
Public License v3 (LGPLv3). Copyright (C) The Qt Company Ltd. and other
contributors. You may modify and replace these shared libraries
and reverse engineer the application to debug those changes. Open
`pyside6/upstream/LICENSES/` for the LGPLv3 and GPLv3 texts. Other components,
including Chromium, have their own terms.

Choose **Open notices folder** to find the files listed here.
The app includes the libraries it needs to run. The optional Qt
source ZIP contains upstream archives and a replacement
example in `REPLACING-QT.md`. Use a copy of the app for changes.
On macOS, changing a library invalidates the app signature. The Windows alpha is unsigned.

On 25 December 2026 CryoOpt modified the QtBase 6.11.2 Cocoa plugin and
QtWidgets for macOS arm64 0.1.0a5 under LGPLv3. The plugin keeps temporary
accessibility elements from deleting their parent table’s interface.
QtWidgets drops stale child records when a list changes. The Mac app
includes `QtWidgets-MODIFICATIONS.md` with the details.

The companion `CryoOpt-0.1.0a5-Qt-sources.zip` is available alongside the
Mac disk image. It contains the upstream sources, both patches, license
texts and instructions to rebuild and replace each component in
`cocoa/README.md` and `widgets/README.md`. These two changes apply only to
the Mac build.

## Where to look in the app

Paths start in the notices folder.

- [Data notices](../cryoopt/resources/DATA_NOTICES.md) credits Raicu et al.
  for the SC-086 measurements, explains the changes and links to CC BY 4.0.
  The synthetic sample projects and CSVs are CC0.
- On Windows, see `native-windows/` for the native library inventory and
  additional license texts. The optional source ZIP maps the Windows DLLs,
  Qt plugins and translations to the corresponding source modules.
- On macOS, `native-macos/inventory.json` maps interpreter libraries to the collected
  license files. When two packages claim the same library, both are listed.
- `qt-modules/` contains license texts and source attributions when the
  additional Qt archives were supplied. Each module records its archive
  checksum and any missing references or parsing warnings.
- `plotly/upstream/` contains additional JavaScript notices for Plotly 7.0.0,
  including the terms for MapLibre GL JS. Check `plotly/package-notice.json`
  for the version and source links.
- [Chromium credits](webengine-source/credits/chromium-credits.html) include
  PDFium when the pinned WebEngine archive and target-specific credits are supplied.
  The adjacent `verified-inputs.json` identifies the checked source files.
  The SPIRV-Headers and SPIRV-Tools entries refer to the terms under
  “SPIR-V Headers” and “SPIR-V Tools” in the same file.
- Under `webengine-source/source/src/3rdparty/chromium/`, see
  `base/third_party/icu/LICENSE`, `v8/third_party/inspector_protocol/LICENSE`
  and `third_party/devtools-frontend/src/front_end/third_party/vscode.web-custom-data/package/LICENSE.md`
  for additional terms in the Qt WebEngine source distribution. On Windows,
  the last file is under `webengine-source/source/vscode.web-custom-data/`.
  Rust notices are under `webengine-source/source/rust/` on Windows.

## Source records

The package folders list Python licenses. The `runtime/` folder covers
the interpreter and packager. The source inventories in `pyside-source/`
and `webengine-source/` record the files checked against upstream archives.
The Chromium credits cover the source tree. They can include components
absent from the compiled library. Exact vendor build options and complete
correspondence between those archives and the binaries remain unverified.

See the [Qt LGPL guide](https://www.qt.io/development/open-source-lgpl-obligations),
[Qt WebEngine licenses](https://doc.qt.io/qt-6.11/qtwebengine-licensing.html)
and [Qt PDF licenses](https://doc.qt.io/qt-6.11/qtpdf-licensing.html).
