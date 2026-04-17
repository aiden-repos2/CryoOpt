import json
from pathlib import Path

import pytest

from cryoopt.application.export_manifest import (
    ExportFileEntry,
    ExportManifest,
    ExportManifestError,
    ExportSourceType,
    export_manifest_json,
    load_export_manifest,
    verify_export_bundle,
)
from cryoopt.contracts.run import EngineIdentity, RunEnvironment

HASH = "sha256:" + "1" * 64


def _manifest(entry: ExportFileEntry) -> ExportManifest:
    return ExportManifest(
        artifact_type=ExportSourceType.ANALYSIS_RUN,
        project_id="project-1",
        project_fingerprint=HASH,
        artifact_hash=HASH,
        exporter=EngineIdentity(package_version="0.1.0.dev0"),
        environment=RunEnvironment(
            python_version="3.12.0", platform="test", dependencies=()
        ),
        requested_figure_formats=(),
        files=(entry,),
        scenario_id="baseline",
        scenario_fingerprint=HASH,
        result_fingerprint=HASH,
    )


def test_manifest_round_trip_is_strict_and_deterministic() -> None:
    entry = ExportFileEntry(
        filename="stages.csv",
        media_type="text/csv; charset=utf-8",
        byte_size=3,
        sha256="sha256:" + "a" * 64,
    )
    manifest = _manifest(entry)

    encoded = export_manifest_json(manifest)

    assert load_export_manifest(encoded) == manifest
    duplicate = encoded.replace(
        b'"project_id": "project-1",',
        b'"project_id":"other","project_id":"project-1",',
    )
    with pytest.raises(ExportManifestError) as raised:
        load_export_manifest(duplicate)
    assert raised.value.code == "EXPORT_MANIFEST_JSON_INVALID"


@pytest.mark.parametrize(
    "filename", ("../run.json", "nested/run.json", "manifest.json")
)
def test_manifest_rejects_unsafe_filenames(filename: str) -> None:
    with pytest.raises(ValueError, match="safe basenames"):
        ExportFileEntry(
            filename=filename,
            media_type="application/json",
            byte_size=0,
            sha256=HASH,
        )


def test_bundle_verifier_rejects_changed_and_extra_files(tmp_path: Path) -> None:
    data = b"abc"
    entry = ExportFileEntry(
        filename="stages.csv",
        media_type="text/csv; charset=utf-8",
        byte_size=len(data),
        sha256=(
            "sha256:ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        ),
    )
    manifest = _manifest(entry)
    (tmp_path / entry.filename).write_bytes(data)
    (tmp_path / "manifest.json").write_bytes(export_manifest_json(manifest))

    assert verify_export_bundle(tmp_path) == manifest

    (tmp_path / entry.filename).write_bytes(b"abd")
    with pytest.raises(ExportManifestError) as changed:
        verify_export_bundle(tmp_path)
    assert changed.value.code == "EXPORT_BUNDLE_FILE_MISMATCH"

    (tmp_path / entry.filename).write_bytes(data)
    (tmp_path / "extra.txt").write_text("extra", encoding="utf-8")
    with pytest.raises(ExportManifestError) as extra:
        verify_export_bundle(tmp_path)
    assert extra.value.code == "EXPORT_BUNDLE_CONTENT_MISMATCH"


def test_bundle_verifier_rejects_a_missing_manifest_with_a_typed_error(
    tmp_path: Path,
) -> None:
    with pytest.raises(ExportManifestError) as raised:
        verify_export_bundle(tmp_path)

    assert raised.value.code == "EXPORT_MANIFEST_UNREADABLE"


def test_unknown_manifest_fields_fail_schema_validation() -> None:
    entry = ExportFileEntry(
        filename="stages.csv",
        media_type="text/csv; charset=utf-8",
        byte_size=0,
        sha256=HASH,
    )
    payload = json.loads(export_manifest_json(_manifest(entry)))
    payload["unexpected"] = True

    with pytest.raises(ExportManifestError) as raised:
        load_export_manifest(json.dumps(payload).encode())
    assert raised.value.code == "EXPORT_MANIFEST_SCHEMA_INVALID"
