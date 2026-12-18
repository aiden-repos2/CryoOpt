"""Build-driver routing and final outer signature for an explicitly matched Qt."""

import os
import subprocess
import sys
from pathlib import Path

from cryoopt.gui.qt_runtime_bootstrap import _LOADER_OVERRIDES
from cryoopt.gui.qt_runtime_manifest import load_runtime_manifest
from tools.desktop.build_inventory import file_hash, write_json
from tools.desktop.matched_build import MatchedBuildInput, write_build_record


def matched_command(
    snapshot: Path, output: Path, packages: tuple[str, ...], context: MatchedBuildInput
) -> list[str]:
    record = output / "qt-build-record.json"
    write_build_record(context, record)
    write_json(output / "qt-build-packages.json", {"packages": list(packages)})
    return [
        sys.executable,
        "-m",
        "PyInstaller",
        "--distpath",
        str(output / "dist"),
        "--workpath",
        str(output / "work"),
        str(snapshot / "tools/desktop/matched_runtime.spec"),
        "--",
        "--build-record",
        str(record),
    ]


def build_environment(
    snapshot: Path, output: Path, context: MatchedBuildInput | None = None
) -> dict[str, str]:
    environment = os.environ.copy()
    if sys.platform == "win32":
        # PyInstaller searches PATH for DLLs, including unrelated app runtimes.
        system = Path(os.environ["SYSTEMROOT"])
        environment["PATH"] = os.pathsep.join(
            (
                str(Path(sys.executable).parent),
                sys.base_prefix,
                str(system / "System32"),
                str(system),
            )
        )
    paths = [str(snapshot / "src"), str(snapshot)]
    if context is not None:
        paths.insert(0, str(context.manifest.python_root))
        for name in (*_LOADER_OVERRIDES, "QML2_IMPORT_PATH", "QML_IMPORT_PATH"):
            environment.pop(name, None)
        environment["PYINSTALLER_STRICT_BUNDLE_CODESIGN_ERROR"] = "1"
        environment["PYINSTALLER_VERIFY_BUNDLE_SIGNATURE"] = "1"
        environment["PYINSTALLER_CONFIG_DIR"] = str(output / "pyinstaller-cache")
    environment["PYTHONPATH"] = os.pathsep.join(paths)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    environment["MPLBACKEND"] = "Agg"
    environment["MPLCONFIGDIR"] = str(output / "matplotlib-cache")
    return environment


def _diagnostic_text(value: str | bytes | None) -> str:
    return value.decode(errors="replace") if isinstance(value, bytes) else value or ""


def _signature_failure(
    output: Path, results: list[dict[str, object]], error: Exception
) -> None:
    try:
        write_json(
            output / "qt-outer-signature.json",
            {
                "steps": results,
                "error": {"type": type(error).__name__, "message": str(error)},
            },
        )
    except Exception as recording_error:
        error.add_note(f"Could not preserve signing diagnostics: {recording_error}")


def finalize_matched_bundle(bundle: Path, context: MatchedBuildInput) -> None:
    from tools.desktop.frozen_runtime_manifest import emit_frozen_manifest

    output = context.manifest.root.parent
    manifest_path = emit_frozen_manifest(bundle, context)
    manifest = load_runtime_manifest(manifest_path)
    original = file_hash(manifest_path)
    command = ["/usr/bin/codesign", "--force", "--sign", "-", str(bundle)]
    verification = [
        "/usr/bin/codesign",
        "--verify",
        "--all-architectures",
        "--deep",
        "--strict",
        str(bundle),
    ]
    results: list[dict[str, object]] = []
    try:
        for step in (command, verification):
            entry: dict[str, object] = {
                "command": step,
                "returncode": None,
                "stdout": "",
                "stderr": "",
            }
            results.append(entry)
            try:
                result = subprocess.run(
                    step, capture_output=True, text=True, timeout=120
                )
            except (subprocess.TimeoutExpired, OSError) as error:
                entry["error"] = {"type": type(error).__name__, "message": str(error)}
                if isinstance(error, subprocess.TimeoutExpired):
                    entry["stdout"] = _diagnostic_text(error.stdout)
                    entry["stderr"] = _diagnostic_text(error.stderr)
                raise
            entry.update(
                returncode=result.returncode, stdout=result.stdout, stderr=result.stderr
            )
            if result.returncode:
                raise RuntimeError("Matched application signature did not verify")
        if file_hash(manifest_path) != original:
            raise RuntimeError("Runtime manifest changed during outer signing")
        if load_runtime_manifest(manifest_path) != manifest:
            raise RuntimeError("Runtime providers changed during outer signing")
        from tools.desktop.frozen_runtime_inventory import bundle_runtime_inventory

        actual = bundle_runtime_inventory(bundle)
        from cryoopt.gui.qt_runtime_records import read_json

        if actual != read_json(manifest.inventory.path, 8 * 1024 * 1024):
            raise RuntimeError("Runtime assets changed during outer signing")
    except Exception as error:
        _signature_failure(output, results, error)
        raise
    write_json(
        output / "qt-outer-signature.json",
        {
            "steps": results,
            "runtime_inventory_unchanged": True,
            "manifest_sha256": original,
            "signing": "local ad-hoc; not notarized",
        },
    )
