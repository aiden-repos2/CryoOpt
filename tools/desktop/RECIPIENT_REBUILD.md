# Rebuild with modified Qt libraries

Use a clean checkout and Python 3.12 or 3.13 on Apple Silicon. Install the
[desktop build dependencies](README.md) with `PySide6==6.11.2` and follow
the [QtBase build recipe](qt_patches/REBUILD_KIT.md). Use a matching
Qt 6.11.2 source tree and the newly built providers. The source archives
and credits are optional inputs. Omit the corresponding flags if unavailable.
See the [third-party notices](notices/INDEX.md) for their scope.

In the commands below, set each task-specific variable to an absolute path.
`CRYO_STAGE`, `CRYO_BUILD` and `CRYO_CHECK` must be fresh destinations.
`CRYO_PYTHON` selects your build environment; its CryoOpt metadata must match
the selected application's version. `CRYO_SITE` is the matching PySide and
Shiboken package directory. `CRYO_LIBRARIES`, `CRYO_COCOA` and `CRYO_OFFSCREEN`
select the newly compiled providers.

```sh
cd "$CRYO_SOURCE"
"$CRYO_PYTHON" -m tools.desktop.stage_qt_runtime \
  --site-packages "$CRYO_SITE" \
  --libraries "$CRYO_LIBRARIES" \
  --cocoa "$CRYO_COCOA" --offscreen "$CRYO_OFFSCREEN" \
  --output "$CRYO_STAGE"
"$CRYO_PYTHON" -m tools.desktop.runtime_manifest --stage "$CRYO_STAGE"
"$CRYO_PYTHON" -m tools.desktop.build \
  --source "$CRYO_SOURCE" \
  --output "$CRYO_BUILD" \
  --qt-runtime-manifest "$CRYO_STAGE/qt-runtime.json" \
  --qtbase-source "$CRYO_QTBASE_SOURCE" \
  --pyside-source-archive "$CRYO_PYSIDE_ARCHIVE" \
  --webengine-source-archive "$CRYO_WEBENGINE_ARCHIVE" \
  --webengine-source-credits "$CRYO_WEBENGINE_CREDITS"
"$CRYO_PYTHON" -m tools.desktop.verify_bundle \
  --bundle "$CRYO_BUILD/dist/CryoOpt.app" --output "$CRYO_CHECK"
```

Stop on a failed stage, manifest, build or verification command. Do not edit a
hash to make a changed library appear unchanged. Staging privately copies and
relocates the selected providers, records their actual bytes and leaves the
installed Python libraries untouched. The builder uses the caller-selected
manifest, collects matching metadata/notices, regenerates the application
inventory and ad-hoc signs the result with `codesign --sign -`.

Startup checks the imported bindings and the actual loaded native frameworks
and platform plugin against the new manifest, before and after application
creation. The installed-app test then exercises a synthetic workflow outside
the checkout. Run the
native regression and recovery checks before treating a new library build as
supported; a successful build alone is not a compatibility pass.
