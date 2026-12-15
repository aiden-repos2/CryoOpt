"""One-folder macOS app using one explicitly selected Qt package tree."""

import sys

from tools.desktop.build_inventory import write_json
from tools.desktop.bundle_version import source_bundle_versions
from tools.desktop.matched_build import select_build_runtime
from tools.desktop.matched_dependency_paths import preserve_runtime_layout
from tools.desktop.matched_spec_inputs import (
    privacy_data,
    spec_inputs,
    verify_runtime_hook_order,
)
from tools.desktop.pyinstaller_policy import PYINSTALLER_EXCLUDES

context, snapshot, output, packages = spec_inputs(sys.argv)
package_version, finder_version = source_bundle_versions(snapshot)
write_json(output / "qt-spec-origins.json", select_build_runtime(context))

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_submodules,
    copy_metadata,
)
from PyInstaller.utils.hooks.qt import pyside6_library_info

from tools.desktop.frozen_runtime_audit import audit_bundle_collection
from tools.desktop.qt_collection import verify_qt_collection, verify_qt_discovery

write_json(
    output / "qt-discovery.json", verify_qt_discovery(context, pyside6_library_info)
)
datas = [(str(output / "notices"), "cryoopt-notices"), *privacy_data(context)]
for name in ("cryoopt", "plotly", "reportlab"):
    datas += collect_data_files(name)
for name in packages:
    datas += copy_metadata(name)
early_hook = snapshot / "tools/desktop/hooks/rthook_matched_qt.py"

with preserve_runtime_layout(context) as dependency_layout:
    a = Analysis(
        [str(snapshot / "tools/desktop/launcher.py")],
        pathex=[
            str(context.manifest.python_root),
            str(snapshot / "src"),
            str(snapshot),
        ],
        binaries=[],
        datas=datas,
        hiddenimports=collect_submodules("cryoopt"),
        hookspath=[str(snapshot / "tools/desktop/hooks")],
        hooksconfig={},
        runtime_hooks=[str(early_hook)],
        excludes=list(PYINSTALLER_EXCLUDES),
        noarchive=False,
        optimize=0,
    )
write_json(output / "qt-dependency-layout.json", dependency_layout)
verify_runtime_hook_order(a.scripts, early_hook)
write_json(
    output / "qt-collection.json",
    verify_qt_collection(context, a.binaries, a.datas, pure=a.pure),
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CryoOpt",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch="arm64",
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe, a.binaries, a.datas, strip=False, upx=True, upx_exclude=[], name="CryoOpt"
)


class MatchedBundle(BUNDLE):
    def _process_bundle_toc(self, toc):
        final_toc = super()._process_bundle_toc(toc)
        write_json(
            output / "qt-bundle-collection.json",
            audit_bundle_collection(context, final_toc),
        )
        return final_toc


app = MatchedBundle(
    coll,
    name="CryoOpt.app",
    icon=str(snapshot / "src/cryoopt/resources/cryoopt.png"),
    bundle_identifier="org.cryoopt.desktop",
    version=finder_version,
    info_plist={"CryoOptPackageVersion": package_version},
)
