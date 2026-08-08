"""Collect existing inputs for reconstructing the five rebuilt QtBase providers."""

import argparse
import shutil
from pathlib import Path

from cryoopt.gui.cocoa_manifest import QT_VERSION, QTBASE_REVISION
from tools.desktop.build_inventory import write_json
from tools.desktop.qtbase_source_kit_builds import build_files, source_files
from tools.desktop.qtbase_source_kit_records import (
    ARCHIVE_NAME,
    ARCHIVE_SHA256,
    STAGE_RECORDS,
    SourceKitInputs,
    prepare_paths,
    snapshot,
    tracked_project,
)
from tools.desktop.qtbase_source_kit_stage import verify_stage


def collect_source_kit(inputs: SourceKitInputs, destination: Path) -> Path:
    inputs, destination = prepare_paths(inputs, destination)
    archive = snapshot(inputs.archive)
    if archive.sha256 != ARCHIVE_SHA256:
        raise ValueError("Source-kit upstream archive identity differs")
    project, git_record = tracked_project(inputs.patch_project)
    source = source_files(inputs)
    upstream, upstream_settings = build_files(inputs, cocoa=False)
    cocoa, cocoa_settings = build_files(inputs, cocoa=True)
    copies = {f"archive/{ARCHIVE_NAME}": archive}
    for prefix, root, paths in (
        ("patch-project", inputs.patch_project, project),
        ("source-snapshot", inputs.source, source),
        ("build-records/upstream", inputs.upstream_build, upstream),
        ("build-records/cocoa", inputs.cocoa_build, cocoa),
        (
            "stage-records",
            inputs.stage,
            [inputs.stage / name for name in STAGE_RECORDS],
        ),
    ):
        copies.update(
            {
                f"{prefix}/{path.relative_to(root).as_posix()}": snapshot(path)
                for path in paths
            }
        )
    if (
        source_files(inputs) != source
        or build_files(inputs, cocoa=False) != (upstream, upstream_settings)
        or build_files(inputs, cocoa=True) != (cocoa, cocoa_settings)
    ):
        raise ValueError("Source-kit configuration changed while collecting inputs")
    providers, observed, patches = verify_stage(inputs)
    record: dict[str, object] = {
        "schema_version": 1,
        "status": "recorded_reconstruction_inputs",
        "scope": "five locally rebuilt QtBase providers only",
        "not_proven": ["historical build inputs", "byte-identical reproducibility"],
        "qt_version": QT_VERSION,
        "qtbase_source_revision": QTBASE_REVISION,
        "patch_project": git_record,
        "patches": patches,
        "build_settings": {"upstream": upstream_settings, "cocoa": cocoa_settings},
        "providers": providers,
        "files": {name: item.record() for name, item in copies.items()},
    }
    destination.mkdir(parents=True, exist_ok=False)
    # The plan survives failed copies; only the final manifest signifies success.
    write_json(
        destination / "collection-inputs.json", {**record, "status": "collecting"}
    )
    for relative, item in copies.items():
        output = destination / relative
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item.path, output)
        copied = snapshot(output)
        if (copied.size, copied.sha256) != (item.size, item.sha256):
            raise ValueError(f"Source-kit copy differs: {relative}")
    for item in (*copies.values(), *observed):
        if snapshot(item.path) != item:
            raise ValueError(f"Source-kit input changed during collection: {item.path}")
    if tracked_project(inputs.patch_project) != (project, git_record):
        raise ValueError("Source-kit tracked project changed during collection")
    for relative, item in copies.items():
        copied = snapshot(destination / relative)
        if (copied.size, copied.sha256) != (item.size, item.sha256):
            raise ValueError(f"Source-kit output changed during collection: {relative}")
    result = destination / "manifest.json"
    pending = destination / "manifest.pending.json"
    write_json(pending, record)
    pending.rename(result)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in (
        "archive",
        "source",
        "upstream-build",
        "cocoa-build",
        "stage",
        "patch-project",
        "output",
    ):
        parser.add_argument(f"--{name}", type=Path, required=True)
    options = parser.parse_args(argv)
    inputs = SourceKitInputs(
        options.archive,
        options.source,
        options.upstream_build,
        options.cocoa_build,
        options.stage,
        options.patch_project,
    )
    print(collect_source_kit(inputs, options.output))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
