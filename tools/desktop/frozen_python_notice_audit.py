"""Check the Python code actually frozen into a desktop bundle against its notices."""

import ast
import hashlib
import importlib.machinery
import importlib.metadata as metadata
import json
import platform
import sys
import sysconfig
import zipfile
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from packaging.utils import canonicalize_name

# CPython includes the platform triplet in this module name, including hyphens.
_SYSCONFIG_MODULE = (
    f"_sysconfigdata_{getattr(sys, 'abiflags', '')}_{sys.platform}_"
    f"{sysconfig.get_config_var('MULTIARCH')}"
)


def _carchive_reader(executable: Path) -> Any:
    from PyInstaller.archive.readers import (  # type: ignore[import-untyped]
        CArchiveReader,
    )

    return CArchiveReader(str(executable))


def _read_json(path: Path) -> object:
    data = path.read_bytes()
    if len(data) > 4 * 1024 * 1024:
        raise ValueError(f"Notice record is too large: {path.name}")
    return json.loads(data)


def _notice_versions(notices: Path) -> dict[str, str]:
    records = _read_json(notices / "inventory.json")
    if not isinstance(records, list) or not records:
        raise ValueError("Package notice inventory is missing or invalid")
    versions: dict[str, str] = {}
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("Invalid package notice record")
        name, version = record.get("name"), record.get("version")
        if not isinstance(name, str) or not isinstance(version, str) or not version:
            raise ValueError("Invalid package notice identity")
        canonical = canonicalize_name(name)
        if canonical in versions:
            raise ValueError("Duplicate package notice identity")
        versions[canonical] = version
    return versions


def _runtime_notices(notices: Path) -> None:
    inventory = _read_json(notices / "runtime/inventory.json")
    if not isinstance(inventory, dict) or not isinstance(
        inventory.get("providers"), dict
    ):
        raise ValueError("Runtime notice inventory is missing or invalid")
    providers = inventory["providers"]
    expected = {
        "cpython": platform.python_version(),
        "pyinstaller": metadata.version("pyinstaller"),
    }
    for name, version in expected.items():
        provider = providers.get(name)
        if (
            not isinstance(provider, dict)
            or provider.get("status") != "collected"
            or provider.get("version") != version
        ):
            raise ValueError(f"Missing matching {name} runtime notice")


def _archive_modules(executable: Path) -> tuple[set[str], set[str], set[str]]:
    archive = _carchive_reader(executable)
    if {entry[-1] for entry in archive.toc.values()} - {"m", "s", "z"}:
        raise ValueError("Frozen executable has unexpected archive contents")
    if "PYZ.pyz" not in archive.toc or archive.toc["PYZ.pyz"][-1] != "z":
        raise ValueError("Frozen executable has no expected Python archive")
    pyz = archive.open_embedded_archive("PYZ.pyz")
    modules = set(pyz.toc)
    namespaces = {name for name, entry in pyz.toc.items() if entry[0] == 3}
    scripts = {name for name, entry in archive.toc.items() if entry[-1] == "s"}
    modules.update(
        name
        for name, entry in archive.toc.items()
        if entry[-1] == "m"
        and name
        not in {
            "pyimod01_archive",
            "pyimod02_importers",
            "pyimod03_ctypes",
            "pyimod04_pywin32",
        }
    )
    if not modules or len(modules) > 20_000 or len(scripts) > 100:
        raise ValueError("Frozen Python archive has an unsupported size")
    if any(
        not isinstance(name, str)
        or len(name) > 512
        or (
            name != _SYSCONFIG_MODULE
            and not all(part.isidentifier() for part in name.split("."))
        )
        for name in modules
    ):
        raise ValueError("Frozen archive contains an invalid Python module name")
    allowed_scripts = {"launcher", "rthook_matched_qt", "pyiboot01_bootstrap"}
    unexpected = sorted(
        name
        for name in scripts
        if name not in allowed_scripts and not name.startswith("pyi_rth_")
    )
    if unexpected:
        raise ValueError(f"Unexpected frozen Python scripts: {', '.join(unexpected)}")
    return modules, scripts, namespaces


def _base_library_roots(path: Path) -> set[str]:
    roots: set[str] = set()
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        if not entries or len(entries) > 5_000:
            raise ValueError("Unsupported Python base-library archive size")
        for entry in entries:
            relative = PurePosixPath(entry.filename)
            if (
                relative.is_absolute()
                or ".." in relative.parts
                or (not entry.is_dir() and relative.suffix != ".pyc")
            ):
                raise ValueError("Unexpected Python base-library entry")
            if entry.is_dir():
                continue
            root = relative.parts[0]
            roots.add(root if len(relative.parts) > 1 else relative.stem)
    return roots


def _analysis_modules(path: Path) -> tuple[set[str], set[str], set[str]]:
    data = path.read_bytes()
    if len(data) > 16 * 1024 * 1024:
        raise ValueError("PyInstaller Analysis record is too large")
    record = ast.literal_eval(data.decode("utf-8"))
    if (
        not isinstance(record, tuple)
        or len(record) != 20
        or not isinstance(record[14], list)
        or not isinstance(record[15], list)
    ):
        raise ValueError("Unsupported PyInstaller Analysis record")
    modules: set[str] = set()
    extensions: set[str] = set()
    namespaces: set[str] = set()
    for entry in record[14]:
        if (
            not isinstance(entry, tuple)
            or len(entry) != 3
            or not all(isinstance(value, str) for value in entry)
            or entry[2] != "PYMODULE"
            or (entry[1] != "-" and not Path(entry[1]).is_absolute())
        ):
            raise ValueError("Invalid PyInstaller pure-module record")
        modules.add(entry[0])
        if entry[1] == "-":
            namespaces.add(entry[0])
    for entry in record[15]:
        if (
            not isinstance(entry, tuple)
            or len(entry) != 3
            or not all(isinstance(value, str) for value in entry)
            or entry[2] not in {"BINARY", "EXTENSION"}
            or not Path(entry[1]).is_absolute()
        ):
            raise ValueError("Invalid PyInstaller binary record")
        if entry[2] == "EXTENSION":
            # PyInstaller writes native separators. PureWindowsPath accepts both.
            destination = PureWindowsPath(entry[0])
            if not destination.parts or destination.anchor or ".." in destination.parts:
                raise ValueError("Unsafe PyInstaller extension destination")
            if "lib-dynload" in destination.parts:
                continue
            extensions.add(destination.parts[0].split(".", 1)[0])
    return modules, extensions, namespaces


def _native_extensions(bundle: Path) -> set[str]:
    native_root = (
        bundle / "Contents/Frameworks"
        if bundle.suffix == ".app"
        else bundle / "_internal"
    )
    if not native_root.is_dir():
        raise ValueError("Frozen bundle has no expected native-code directory")
    suffixes = tuple(
        suffix for suffix in importlib.machinery.EXTENSION_SUFFIXES if suffix != ".so"
    )
    roots: set[str] = set()
    for path in native_root.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(native_root)
        tagged = path.name.endswith(suffixes)
        package_so = path.suffix == ".so" and len(relative.parts) > 1
        if not tagged and not package_so:
            continue
        if not path.resolve().is_relative_to(bundle.resolve()):
            raise ValueError("Frozen extension escapes the bundle")
        if "lib-dynload" in relative.parts:
            continue
        roots.add(relative.parts[0].split(".", 1)[0])
    return roots


def audit_frozen_python_notices(
    bundle: Path, notices: Path, *, analysis_toc: Path | None = None
) -> dict[str, object]:
    """Reject missing package notices for shipped Python modules and extensions."""
    bundle = bundle.resolve(strict=True)
    notices = notices.resolve(strict=True)
    if bundle.suffix == ".app":
        executable = bundle / "Contents/MacOS/CryoOpt"
        embedded_notices = bundle / "Contents/Resources/cryoopt-notices"
        base_library = bundle / "Contents/Resources/base_library.zip"
    else:
        executable = bundle / ("CryoOpt.exe" if sys.platform == "win32" else "CryoOpt")
        embedded_notices = bundle / "_internal/cryoopt-notices"
        base_library = bundle / "_internal/base_library.zip"
    if not executable.is_file():
        raise ValueError("Frozen bundle executable is missing")
    for relative in ("inventory.json", "runtime/inventory.json"):
        build_data = (notices / relative).read_bytes()
        bundled_data = (embedded_notices / relative).read_bytes()
        if build_data != bundled_data:
            raise ValueError(f"Bundled notice differs from build notice: {relative}")
    prepared_index = notices / "INDEX.md"
    bundled_index = embedded_notices / "INDEX.md"
    index_failure = ""
    if not prepared_index.is_file() or not bundled_index.is_file():
        index_failure = "notice index missing"
    elif (
        not prepared_index.read_bytes()
        or prepared_index.read_bytes() != bundled_index.read_bytes()
    ):
        index_failure = "notice index differs or is empty"
    versions = _notice_versions(notices)
    _runtime_notices(notices)
    modules, scripts, namespaces = _archive_modules(executable)
    roots = {name.split(".", 1)[0] for name in modules}
    roots.update(_base_library_roots(base_library))
    roots.update(_native_extensions(bundle))
    if analysis_toc is not None:
        expected_modules, extension_roots, expected_namespaces = _analysis_modules(
            analysis_toc
        )
        if expected_modules != modules or expected_namespaces != namespaces:
            raise ValueError("Shipped Python modules differ from PyInstaller Analysis")
        roots.update(extension_roots)
    mapping = metadata.packages_distributions()
    missing: set[str] = set()
    unknown: set[str] = set()
    versions_changed: set[str] = set()
    third_party: set[str] = set()
    for root in roots:
        if root in sys.stdlib_module_names or root == _SYSCONFIG_MODULE:
            continue
        if root in {"cryoopt", "tools"}:
            if "cryoopt" not in versions:
                missing.add("cryoopt")
            continue
        if root == "_pyi_rth_utils":
            continue
        owners = mapping.get(root)
        if not owners:
            unknown.add(root)
            continue
        for owner in owners:
            name = canonicalize_name(owner)
            third_party.add(name)
            if name not in versions:
                missing.add(name)
            elif metadata.version(owner) != versions[name]:
                versions_changed.add(name)
    if missing or unknown or versions_changed or index_failure:
        failures = []
        if index_failure:
            failures.append(index_failure)
        if missing:
            failures.append("missing notices: " + ", ".join(sorted(missing)))
        if unknown:
            failures.append("unknown Python owners: " + ", ".join(sorted(unknown)))
        if versions_changed:
            failures.append("version mismatch: " + ", ".join(sorted(versions_changed)))
        raise ValueError("Frozen Python notice audit failed: " + "; ".join(failures))
    with executable.open("rb") as stream:
        archive_hash = "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()
    return {
        "schema_version": 1,
        "status": "passed",
        "archive_sha256": archive_hash,
        "analysis_verified": analysis_toc is not None,
        "module_count": len(modules),
        "script_count": len(scripts),
        "third_party_distributions": sorted(third_party),
    }
