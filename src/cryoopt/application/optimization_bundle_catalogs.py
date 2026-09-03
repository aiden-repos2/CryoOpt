"""Keep local pinned catalog files beside frozen optimization inputs."""

import os
from collections.abc import Mapping
from pathlib import Path

from cryoopt.contracts.catalog import CatalogManifestReference, SourceKind
from cryoopt.contracts.optimization_problem import InputProjectRef, OptimizationProblem
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.io.catalog_json import load_catalog_file, read_catalog_bytes
from cryoopt.io.project_json import load_system_project, read_project_bytes


def local_catalog_pins(
    problem: OptimizationProblem,
    reference: InputProjectRef,
    project: SystemProjectV2,
) -> tuple[CatalogManifestReference, ...]:
    pins = list(project.catalog_manifests)
    if problem.mode == "generated_cable" and problem.source_project == reference:
        assert problem.generated_cable is not None
        pins.extend(
            option.catalog_manifest
            for option in problem.generated_cable.construction_options
            if option.catalog_manifest is not None
        )
    by_key: dict[tuple[str, str], CatalogManifestReference] = {}
    for pin in pins:
        key = (pin.catalog_id, pin.catalog_version)
        existing = by_key.get(key)
        if existing is not None and existing != pin:
            raise ValueError(f"catalog {pin.catalog_id} has conflicting pins")
        by_key[key] = pin
    local = tuple(
        pin for pin in by_key.values() if pin.source_kind is not SourceKind.BUNDLED
    )
    paths = tuple(pin.resource_path for pin in local)
    if any(
        path is not None and Path(path).parts[0] == "project.json" for path in paths
    ):
        raise ValueError("catalog resource path cannot replace the project file")
    if len(set(paths)) != len(paths):
        raise ValueError("different catalogs cannot share one resource path")
    return local


def bundled_catalog_paths(
    directory: Path,
    pins: Mapping[tuple[str, str], CatalogManifestReference],
) -> dict[tuple[str, str], Path]:
    """Give each pinned bundled snapshot a content-addressed bundle path."""
    paths = {
        key: directory / "bundled_catalogs" / f"{pin.content_hash[7:]}.json"
        for key, pin in pins.items()
    }
    if len(set(paths.values())) != len(paths):
        raise ValueError("bundled catalog snapshots have conflicting file names")
    return paths


def copy_catalog_resources(
    pins: tuple[CatalogManifestReference, ...],
    source_project_path: Path | None,
    input_directory: Path,
    project: SystemProjectV2,
) -> None:
    if pins and source_project_path is None:
        raise ValueError("local catalogs require their source project path")
    if source_project_path is None:
        return
    if load_system_project(read_project_bytes(source_project_path)) != project:
        raise ValueError("catalog source path does not contain the pinned project")
    source_directory = source_project_path.resolve(strict=True).parent
    for pin in pins:
        source = _contained_resource(source_directory, pin)
        data = read_catalog_bytes(source)
        if load_catalog_file(data).manifest != pin:
            raise ValueError(f"catalog {pin.catalog_id} differs from its pin")
        assert pin.resource_path is not None
        destination = input_directory / pin.resource_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)


def verify_catalog_resources(
    pins: tuple[CatalogManifestReference, ...], input_directory: Path
) -> None:
    expected_files = {"project.json"} | {
        pin.resource_path for pin in pins if pin.resource_path is not None
    }
    expected_dirs = {"."}
    for name in expected_files:
        parent = Path(name).parent
        while parent != Path("."):
            expected_dirs.add(parent.as_posix())
            parent = parent.parent
    actual_files: set[str] = set()
    actual_dirs: set[str] = set()
    for directory, subdirs, filenames in os.walk(input_directory, followlinks=False):
        root = Path(directory)
        actual_dirs.add(root.relative_to(input_directory).as_posix())
        for name in (*subdirs, *filenames):
            if (root / name).is_symlink():
                raise ValueError("optimization input cannot contain a symlink")
        actual_files.update(
            (root / name).relative_to(input_directory).as_posix() for name in filenames
        )
    if actual_files != expected_files or actual_dirs != expected_dirs:
        raise ValueError("optimization input has missing or extra catalog files")
    for pin in pins:
        source = _contained_resource(input_directory, pin)
        if load_catalog_file(read_catalog_bytes(source)).manifest != pin:
            raise ValueError(f"saved catalog {pin.catalog_id} differs from its pin")


def _contained_resource(directory: Path, pin: CatalogManifestReference) -> Path:
    assert pin.resource_path is not None
    boundary = directory.resolve(strict=True)
    resource = (boundary / pin.resource_path).resolve(strict=True)
    if not resource.is_relative_to(boundary) or not resource.is_file():
        raise ValueError("catalog resource escapes its project directory")
    return resource


__all__ = [
    "bundled_catalog_paths",
    "copy_catalog_resources",
    "local_catalog_pins",
    "verify_catalog_resources",
]
