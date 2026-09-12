"""Map CryoOpt's source version to valid macOS bundle metadata."""

import ast
import plistlib
import tomllib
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
