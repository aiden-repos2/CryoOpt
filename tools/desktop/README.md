# Build and test the desktop app

Use Python 3.12 or 3.13 on the target platform.

The desktop icon pairs three white cooling stages with a pale blue degree sign.
The editable drawing is [cryoopt.svg](cryoopt.svg). After changing it, export
it at 1024 × 1024 pixels to `src/cryoopt/resources/cryoopt.png` with a
transparent background. Qt and the desktop build use the same PNG.

## Build a fresh one-folder application

From a clean checkout and isolated virtual environment:

```sh
python -m pip install ".[dev,desktop,desktop-dev,desktop-build]"
python -m build --wheel --outdir out/wheels
python -m pip install --no-index --no-deps --force-reinstall --find-links out/wheels cryoopt
python -m tools.desktop.build --output out/desktop-build
```

Use a fresh wheel directory. The first install supplies the dependencies.
Installing the resulting wheel by package name removes pip's record of the
local source path. A direct path to the wheel or an editable install leaves
`direct_url.json` in the distribution metadata. The builder rejects that
file in the frozen application. The [Windows trial](../../docs/user/WINDOWS_TRIAL.md)
performs these steps automatically with `--build-bundle`.

Use `--exploratory` explicitly for uncommitted work. It records the dirty state,
copies exact inputs before building, and refuses a source change during that
copy. Archived sources require `--source-revision COMMIT`; the Linux runner
independently checks the archive's embedded commit ID. Existing output paths are
never reused. No command installs into Applications, `/opt`, or a user profile.

Use a new output directory for each build.

PyInstaller's Qt hooks collect the WebEngine helper, ICU data, resource packs,
translations, and Qt plugins. Package data includes Plotly's offline JavaScript,
CryoOpt's reference resources, and ReportLab's Vera fonts. Frozen smoke testing
must demonstrate these actually work; merely finding files is insufficient.

The snapshot-owned QtQml hook retains its runtime dependencies but does not
collect the entire optional QML plugin tree. CryoOpt uses Widgets/WebEngine and
has no QML application files. If that changes, explicitly add and verify the
required QML modules. Do not remove QtQuick/QtQml shared libraries blindly: they
are dependencies of WebEngine. Check the actual rebuilt bundle inventory and
chart smoke results before accepting its module selection.

## Temporary installation, smoke, and removal

On macOS:

```sh
python -m tools.desktop.verify_bundle \
  --bundle out/desktop-build/dist/CryoOpt.app \
  --output out/desktop-smoke
```

On Linux or Windows use `dist/CryoOpt`; the Windows folder contains
`CryoOpt.exe`. The verifier copies the complete bundle into a new
temporary directory, removes Python/Qt search overrides, and runs outside the
checkout. It exercises the actual shell, background validation and analysis,
offline Plotly, accessible source tables, report preview/PDF/fonts, save,
run-file loading, and local draft recovery. It preserves screenshots, figures,
PDF, logs and diagnostics, then removes the temporary installation only.

`--qt-platform offscreen` is an explicitly labeled widget check; omit it for
the host desktop. `--upgrade-from PREVIOUS_BUNDLE` first smokes the old copy,
preserves a rollback copy, installs the new bundle and opens the old app's exact
`saved-project.json` through the new desktop. It checks that the old file stays
unchanged, the requested file was actually opened, and its inputs/results agree
with the previous recorded run. A same-build replacement is a reinstall;
different bundles with the same package version are not called version upgrades.

On an upgrade, the check accepts the original set of v1 model cards only when
the new run uses the current set for the same models. It verifies each run
against its complete set of cards and lists any changes in `updated_model_cards`.
The inputs, numerical policy, model versions, results and statuses must still
match exactly. A replacement at the same package version always requires the
same result fingerprint.

## Interrupted-session recovery check

To test recovery after an interrupted session, run

```sh
python -m tools.desktop.verify_recovery \
  --bundle out/desktop-build/dist/CryoOpt.app \
  --output out/desktop-restart-recovery
```

Use `dist/CryoOpt` on Linux or Windows. This separate verifier copies the bundle to a
temporary installation and uses only newly created synthetic projects and a
test-owned recovery store. For both valid edits and incomplete numeric text,
one process edits actual builder controls and exits abruptly after its recovery
copy is written and checked. A second process cancels inspection, explicitly
recovers through the real dialogs, and saves to a separate destination.
The original project must stay unchanged. Only the temporary installation and its owned processes are cleaned up.

As with smoke verification, `--qt-platform offscreen` labels a widget-only run.
This checks restart after a completed recovery write, not power loss or a write
interrupted midway. Passing the source subprocess tests does not imply a frozen
app or native platform passed this command.

## Manual installation

For manual installation, copy the whole `.app` or Linux directory into a chosen
user-owned directory. Launch `CryoOpt.app/Contents/MacOS/CryoOpt` or
`CryoOpt/CryoOpt`. Quit before upgrading; keep the old bundle until verification
passes. Remove that exact application directory to uninstall. User projects and
recovery copies are separate and must not be removed implicitly. No file
associations, auto-updater or privileged installer are added.

## Dedicated Ubuntu desktop environment

The older `tools/linux` image tests the core only and lacks Qt system libraries.
Build this separate image from the small tooling context:

```sh
docker build -f tools/desktop/Dockerfile -t cryoopt-ubuntu-desktop tools
git archive HEAD | docker run --rm -i \
  --mount type=bind,source=ABSOLUTE_NEW_OUTPUT,target=/output \
  cryoopt-ubuntu-desktop 3.12 "$(git rev-parse HEAD)"
```

Repeat with 3.13. The container runs as a non-root user. Xvfb and Openbox handle windows and
keyboard focus. Tini reaps child processes after each test. The runner records the
archive identity, installs the archived package, runs lint/type checks, a source
desktop smoke and the full test suite, builds distributions, then builds and
smokes an isolated Linux bundle. Use a new, writable output directory for the
build, logs and test reports. Pytest keeps its temporary files inside the
container so directory operations use the Linux filesystem.

If Chromium's sandbox cannot start, check the container's permissions.
Do not run the container in privileged mode or pass `--no-sandbox`.

The image includes GTK 3 and CUPS runtime libraries for the retained Qt desktop-
theme and printer plugins. These must be present when PyInstaller collects
dependencies, even though the Xvfb smoke can pass without loading those plugins.
Check the rebuilt bundle's dependency resolution separately; a successful chart
does not verify native theme or printer integration.

## Installation and notices

Copy the entire application bundle to a user-writable folder. Quit before replacing it. Keep projects and recovery copies separate. macOS builds use local ad-hoc signing. Test a new installation on its target OS before relying on it.

See [Qt runtime notices](notices/README.md) for license coverage. Complete the component inventory, notices and corresponding source materials before redistribution.

A standard pip install leaves Qt unchanged. The [macOS 0.1.0a5 release](#apply-both-macos-010a5-accessibility-fixes)
requires two of the [Qt accessibility patches](qt_patches/README.md).

See [Rebuild with modified Qt libraries](RECIPIENT_REBUILD.md) to select a custom runtime.

For optional PySide and WebEngine attribution files use `--pyside-source-archive` and `--webengine-source-archive` with the matching upstream packages. `--webengine-source-credits` additionally takes a directory of generated credits. See the [notice index](notices/INDEX.md).

## Check installed measurement workflows

Use a new output folder. On macOS, run the installed executable directly
to test both heater sweep imports and export the differences between two
wiring layouts.

```sh
out/desktop-build/dist/CryoOpt.app/Contents/MacOS/CryoOpt \
  --measurement-check --output out/measurement-check
```

On Linux use `dist/CryoOpt/CryoOpt`, or `dist/CryoOpt/CryoOpt.exe` on
Windows, under the chosen build folder. Inspect `measurement-check.json`
and the saved results after the process exits.

## Prepare a Windows x64 portable build

Use a clean checkout and a short, writable folder outside it. The trial
installs the project wheel and pins PySide6 6.11.2 and Plotly 7.0.0.
Run these PowerShell blocks from the repository root in the same session.
Choose a new work folder for every build. For a completed trial of this
revision, set `$trial` to the printed results folder and skip the trial command.

```powershell
$ErrorActionPreference = 'Stop'
$work = Join-Path $env:USERPROFILE 'cryo-build'
New-Item -ItemType Directory -Path $work | Out-Null
$trial = Join-Path $work 'trial'
.\Run-Windows-Trial.cmd --build-bundle --output $trial
if ($LASTEXITCODE) { throw 'Windows trial failed' }
$python = Join-Path $trial 'environment\Scripts\python.exe'
```

### Generate Windows Chromium credits

Place the matching Windows Qt sources ZIP in `$work`. It must contain
the ten upstream Qt and PySide 6.11.2 archives under `upstream` and the
reviewed `native-windows` notices for this exact set of DLLs, extensions
and helper executables. A changed native dependency requires a new
provider and license review.

```powershell
$stem = 'CryoOpt-0.1.0a5-Windows-x64'
$kitZip = Join-Path $work "$stem-Qt-sources.zip"
```

Extract the kit and generate the Chromium credits. The
generator checks the pinned WebEngine archive, extracts the license inputs
into a temporary folder, then runs Chromium's `tools/licenses/licenses.py`
with `--target-os win`. These are source-tree credits and may cover components
absent from the compiled library.

```powershell
Expand-Archive -LiteralPath $kitZip -DestinationPath $work
$kit = Join-Path $work "$stem-Qt-sources"
$version = '6.11.2'
$qt = Join-Path $kit 'upstream'
$credits = Join-Path $work 'credits'
$webengine = Join-Path $qt "qtwebengine-everywhere-src-$version.tar.xz"
& $python -m tools.desktop.windows_credits --archive $webengine --output $credits
if ($LASTEXITCODE) { throw 'Chromium credit generation failed' }
```

Use a fresh `$credits` path. The generator checks the HTML and the inventory
of 882 source inputs, including metadata omitted from Chromium's dependency
file. Keep `win-credits.html`, `credits-generation.json`,
`credits-corrected-generation.json` and `generator-input-inventory.json`
together. The builder verifies these records against the archive.

### Build the application

```powershell
$out = Join-Path $work 'build'
$options = @(
    '--windowed', '--output', $out,
    '--windows-notices', "$kit\native-windows",
    '--qt-module-archives', $qt,
    '--pyside-source-archive', "$qt\pyside-setup-everywhere-src-$version.tar.xz",
    '--webengine-source-archive', $webengine,
    '--webengine-source-credits', $credits
)
& $python -m tools.desktop.build @options
if ($LASTEXITCODE) { throw 'Desktop build failed' }
```

The windowed launcher hides the console. The Windows builder limits DLL
lookup to Python and Windows directories. With `--windows-notices` it checks
the native files against the reviewed provider hashes, copies the notices
and examples, and removes installation metadata before recording
`bundle-files.json`. Without this option the inventory describes a diagnostic
build. Keep the build directory private.

### Check the portable ZIP

Archive the complete folder without further edits. Extract into a new
directory. The following checks compare the extracted files with the final
inventory and run the packaged app.

```powershell
$appZip = Join-Path $work "$stem.zip"
$check = Join-Path $work 'unpacked'
if ((Test-Path $appZip) -or (Test-Path $check)) { throw 'Use fresh paths' }
& $python -m zipfile -c $appZip "$out\dist\CryoOpt"
if ($LASTEXITCODE) { throw 'ZIP creation failed' }
Expand-Archive -LiteralPath $appZip -DestinationPath $check
$app = Join-Path $check 'CryoOpt'
@'
import json, sys
from pathlib import Path
from tools.desktop.build_inventory import bundle_inventory
app, inventory = map(Path, sys.argv[1:])
if bundle_inventory(app) != json.loads(inventory.read_bytes()):
    raise SystemExit("Extracted application differs from the build")
'@ | & $python - $app "$out\bundle-files.json"
if ($LASTEXITCODE) { throw 'Inventory mismatch' }
& $python -m tools.desktop.verify_bundle --bundle $app --output "$work\smoke"
if ($LASTEXITCODE) { throw 'Desktop check failed' }
& $python -m tools.desktop.verify_recovery --bundle $app --output "$work\recovery"
if ($LASTEXITCODE) { throw 'Recovery check failed' }
$run = Start-Process -FilePath "$app\CryoOpt.exe" -WorkingDirectory $work `
    -ArgumentList '--measurement-check','--output','measurements' -Wait -PassThru
if ($run.ExitCode) { throw 'Measurement check failed' }
```

Inspect the results, test the extracted app manually and check both ZIPs for
local paths and credentials. Publish the application ZIP and the optional
Qt sources ZIP together. In the release notes, tell users to extract the
entire application ZIP and open `CryoOpt.exe`. Verify both downloads against
the tested files before announcing the release.

## Prepare a standard Apple silicon build with source notices

Use the stock PySide6, Essentials, Addons and Shiboken 6.11.2 wheels and
Plotly 7.0.0. Add `"PySide6==6.11.2" "plotly==7.0.0"` to the first install
command above, follow both wheel steps, then use the build command below. Set
`QT_SOURCES` to the directory of unmodified [Qt module archives](https://download.qt.io/archive/qt/6.11/6.11.2/submodules/)
and the [PySide release archive](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.11.2-src/).
Use the `*-everywhere-src-6.11.2.tar.xz` releases of qtbase, qtdeclarative,
qtimageformats, qtpositioning, qtserialport, qtsvg, qttranslations,
qtwebchannel, qtwebengine and pyside-setup. Set `CREDITS` to the reviewed
macOS Chromium credits directory containing the generated HTML, both
generation records and the generator input inventory. Choose a fresh
`OUTPUT` outside the checkout.

```sh
python -m tools.desktop.build --output "$OUTPUT" \
  --qt-module-archives "$QT_SOURCES" \
  --pyside-source-archive "$QT_SOURCES/pyside-setup-everywhere-src-6.11.2.tar.xz" \
  --webengine-source-archive "$QT_SOURCES/qtwebengine-everywhere-src-6.11.2.tar.xz" \
  --webengine-source-credits "$CREDITS"
```

The standard builder reads the minimum macOS version from the native
binaries before signing. Test the installed app on each supported OS.
Keep the build directory private. It records local paths for diagnostics.
Check the files in the mounted image separately for local paths, license
coverage and matching source. Supply the source archives and replacement
instructions alongside the image. A version match alone cannot identify
the vendor's exact source changes and build settings.

### Apply both macOS 0.1.0a5 accessibility fixes

The standard build above is an intermediate app. The Apple silicon release
uses two changes to QtBase 6.11.2. First rebuild the Cocoa plugin with the
[borrowed identifier patch](qt_patches/qt-6.11.2-cocoa-borrowed-id.patch)
to keep the selected diagnostic row accessible. Then rebuild QtWidgets with
the [table cache patch](qt_patches/qt-6.11.2-table-cache-lifetime.patch)
to keep a chart menu accessible when reopening a saved study.

Extract the matching Mac Qt source ZIP. Read `cocoa/README.md` and
`widgets/README.md` for prerequisites. Start in the extracted folder
containing `SHA256SUMS`. Use a fresh writable directory without spaces
and set `OUTPUT` to the absolute build folder from the previous step.
Run these commands in the same shell. The fourth argument to
`widgets/replace.sh` adds the dated notice to this fresh build.

```sh
set -eu
shasum -a 256 --quiet -c SHA256SUMS
APP="$OUTPUT/dist/CryoOpt.app"
bash cocoa/rebuild.sh "$APP" "$PWD/build-cocoa"
bash cocoa/replace.sh "$APP" "$PWD/build-cocoa/platforms/libqcocoa.dylib" "$PWD/with-cocoa"
APP="$PWD/with-cocoa/CryoOpt.app"
bash widgets/build.sh "$APP" "$PWD/build-widgets"
bash widgets/replace.sh "$APP" "$PWD/build-widgets/QtWidgets" "$PWD/with-both" "$PWD/widgets/QtWidgets-MODIFICATIONS.md"
APP="$PWD/with-both/CryoOpt.app"
bash widgets/test.sh "$APP" "$PWD/build-widgets"
bash cocoa/test.sh "$APP" "$PWD/build-cocoa"
cmp widgets/QtWidgets-MODIFICATIONS.md "$APP/Contents/Resources/cryoopt-notices/QtWidgets-MODIFICATIONS.md"
codesign --verify --deep --strict "$APP"
```

Use the final `APP` for smoke and recovery tests, the inventory and the DMG.
With accessibility and automatic selection enabled, read the selected row
after validating a blank project and optimizing a project of unknown capacity.
Save, reopen and export the study. Verify the candidates and chart menu.
Distribute the Mac source ZIP alongside the DMG with the matching commit,
both patches, notices, rebuild scripts and checksums for the final files.

### Package the verified app in a disk image

For a plain drag-to-install window, run these commands on macOS in the
same shell as the build. They stage only the verified app and an Applications
link. The Apple silicon release also has a custom Finder background, volume
icon and icon positions. Those are cosmetic and absent from this recipe.

```sh
(
  set -eu
  : "${APP:?Set APP to the verified app copy with both rebuilt Qt components}"
  IMAGE="$OUTPUT/image"
  codesign --verify --deep --strict "$APP"
  mkdir "$IMAGE"
  mkdir "$IMAGE/stage"
  ditto --norsrc --noextattr --noqtn "$APP" "$IMAGE/stage/CryoOpt.app"
  ln -s /Applications "$IMAGE/stage/Applications"
  hdiutil makehybrid -hfs -hfs-volume-name CryoOpt -o "$IMAGE/plain.dmg" "$IMAGE/stage"
  mkdir "$IMAGE/mount"
  hdiutil attach -readwrite -nobrowse -noautoopen -mountpoint "$IMAGE/mount" "$IMAGE/plain.dmg"
  trap 'hdiutil detach "$IMAGE/mount"' EXIT
  xattr -drs com.apple.FinderInfo "$IMAGE/mount/CryoOpt.app"
  codesign --verify --deep --strict "$IMAGE/mount/CryoOpt.app"
  hdiutil detach "$IMAGE/mount"
  trap - EXIT
  hdiutil convert "$IMAGE/plain.dmg" -format UDZO -imagekey zlib-level=9 -o "$IMAGE/CryoOpt.dmg"
  hdiutil verify "$IMAGE/CryoOpt.dmg"
)
```

Mount `$OUTPUT/image/CryoOpt.dmg` read-only, copy the app to a new temporary
directory, then repeat the [installed checks](#temporary-installation-smoke-and-removal)
on that copy. Check the mounted files and their extended attributes for
local paths or provenance records before sharing. A valid disk image alone
does not establish that the app will launch on another Mac.
