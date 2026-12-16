"""Map CryoOpt's source version to valid macOS bundle metadata."""

import ast
import platform
import plistlib
import subprocess
import tomllib
from collections.abc import Iterator
from pathlib import Path

from packaging.version import InvalidVersion, Version


def finder_version(package_version: str) -> str:
    try:
        parsed = Version(package_version)
    except InvalidVersion as error:
        raise ValueError("CryoOpt package version is not PEP 440") from error
    if parsed.epoch or len(parsed.release) != 3:
        raise ValueError("CryoOpt package version needs three release numbers")
    return ".".join(str(number) for number in parsed.release)


def source_bundle_versions(snapshot: Path) -> tuple[str, str]:
    project = tomllib.loads((snapshot / "pyproject.toml").read_text())
    package_version = project["project"]["version"]
    if not isinstance(package_version, str):
        raise ValueError("CryoOpt package version must be a string")
    finder = finder_version(package_version)
    if str(Version(package_version)) != package_version:
        raise ValueError("CryoOpt package version must be canonical PEP 440")
    tree = ast.parse((snapshot / "src/cryoopt/version.py").read_text())
    runtime_versions = [
        node.value.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "__version__"
            for target in node.targets
        )
        and isinstance(node.value, ast.Constant)
    ]
    if runtime_versions != [package_version]:
        raise ValueError("CryoOpt source and project versions differ")
    return package_version, finder


def verified_bundle_version(bundle: Path) -> str | None:
    if bundle.suffix != ".app":
        return None
    with (bundle / "Contents/Info.plist").open("rb") as source:
        metadata = plistlib.load(source)
    if not isinstance(metadata, dict):
        raise ValueError("macOS bundle metadata must be a dictionary")
    package_version = metadata.get("CryoOptPackageVersion")
    if not isinstance(package_version, str):
        raise ValueError("macOS bundle omits CryoOpt package version")
    finder = finder_version(package_version)
    if finder == "0.0.0" or metadata.get("CFBundleShortVersionString") != finder:
        raise ValueError("macOS bundle version does not match CryoOpt")
    return package_version


def _macos_binaries(bundle: Path) -> Iterator[tuple[str, dict[str, int]]]:
    # macholib is a macOS dependency of PyInstaller.
    from macholib.mach_o import CPU_TYPE_NAMES, LC_BUILD_VERSION, LC_VERSION_MIN_MACOSX
    from macholib.MachO import MachO
    from macholib.util import iter_platform_files

    for path in iter_platform_files(bundle):
        versions = {}
        for header in MachO(path).headers:
            arch = CPU_TYPE_NAMES[header.header.cputype].lower()
            for command, data, _ in header.commands:
                if command.cmd == LC_BUILD_VERSION:
                    versions[arch] = data.minos
                elif command.cmd == LC_VERSION_MIN_MACOSX:
                    versions[arch] = data.version
        yield path, versions


def minimum_macos(bundle: Path) -> str:
    """Read the deployment target of every binary for this native build."""
    arch = platform.machine().lower()
    minimum = 0
    for path, versions in _macos_binaries(bundle):
        if arch not in versions:
            raise ValueError(f"No {arch} macOS deployment target in {path}")
        minimum = max(minimum, versions[arch])
    if not minimum:
        raise ValueError("No native deployment targets in the application")
    return f"{minimum >> 16}.{(minimum >> 8) & 255}.{minimum & 255}"


def version_standard_bundle(snapshot: Path, bundle: Path) -> None:
    """Set source versions on the default PyInstaller app and renew its signature."""
    package, finder = source_bundle_versions(snapshot)
    info = bundle / "Contents/Info.plist"
    if info.is_symlink() or not info.resolve().is_relative_to(bundle.resolve()):
        raise ValueError("macOS bundle metadata must be inside the application")
    metadata = plistlib.loads(info.read_bytes())
    if not isinstance(metadata, dict):
        raise ValueError("macOS bundle metadata must be a dictionary")
    metadata.update(CFBundleShortVersionString=finder, CryoOptPackageVersion=package)
    metadata["LSMinimumSystemVersion"] = minimum_macos(bundle)
    info.write_bytes(plistlib.dumps(metadata))
    subprocess.run(
        ["/usr/bin/codesign", "--force", "--sign", "-", str(bundle)], check=True
    )
    subprocess.run(
        ["/usr/bin/codesign", "--verify", "--deep", "--strict", str(bundle)],
        check=True,
    )
