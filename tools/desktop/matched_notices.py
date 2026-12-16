"""Add native notice resources before sealing a macOS bundle."""

from pathlib import Path
from typing import Any

from tools.desktop.build_inventory import write_json
from tools.desktop.conda_notice_files import digest
from tools.desktop.macos_native_notices import collect_macos_native_notices


def _package_notices(
    package: dict[str, Any], notices: Path, target: Path
) -> dict[str, object]:
    # Installed records and recipes contain local cache paths and build settings.
    directory = Path(package["directory"])
    licenses = {}
    for relative, record in package["files"].items():
        if record["kind"] != "license":
            continue
        path = notices / directory / relative
        if path.resolve(strict=True) != path or not path.is_relative_to(notices):
            raise ValueError("Expected a local staged license file")
        payload = path.read_bytes()
        if digest(payload) != record["sha256"]:
            raise ValueError("Native license changed after collection")
        destination = target / directory / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as stream:
            stream.write(payload)
        licenses[relative] = record["sha256"]
    fields = (
        "name",
        "version",
        "build",
        "subdir",
        "declared_license",
        "directory",
        "status",
        "missing",
    )
    return {
        **{key: package[key] for key in fields if key in package},
        "license_files": licenses,
    }


def add_native_notices(bundle: Path, output: Path, analysis_toc: Path) -> None:
    bundle = bundle.resolve(strict=True)
    for path in (bundle / "Contents/Frameworks").rglob("*"):
        if path.name.startswith(("libreadline.", "readline.")) and path.suffix in {
            ".so",
            ".dylib",
        }:
            raise ValueError(f"Unexpected readline dependency in desktop app: {path}")
    target = bundle / "Contents/Resources/cryoopt-notices/native-macos"
    if not target.parent.is_dir() or target.parent.resolve() != target.parent:
        raise ValueError("Expected a real bundle notice resources directory")
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"Bundled native notices already exist: {target}")
    notices = output.resolve() / "notices/native-macos"
    inventory: dict[str, Any] = collect_macos_native_notices(
        bundle, analysis_toc, notices
    )
    target.mkdir()
    binary_fields = (
        "bundle_path",
        "bundle_sha256",
        "status",
        "notice_packages",
        "package",
    )
    summary = {
        key: inventory[key]
        for key in (
            "schema_version",
            "status",
            "scope",
            "limitations",
            "excluded_binary_count",
        )
        if key in inventory
    }
    summary["binaries"] = [
        {key: entry[key] for key in binary_fields if key in entry}
        for entry in inventory["binaries"]
    ]
    summary["packages"] = {
        name: _package_notices(package, notices, target)
        for name, package in inventory["packages"].items()
    }
    write_json(target / "inventory.json", summary)
