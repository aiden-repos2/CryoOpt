"""Verify the saved result before writing the export directory."""

import hashlib
from pathlib import Path
from typing import Literal

from cryoopt.application.contributor_export import stage_contributors_csv
from cryoopt.application.export_bundle import (
    BundleFile,
    ExportErrorKind,
    ResultExportError,
    check_export_destination,
    publish_export_bundle,
    validated_bundle_files,
)
from cryoopt.application.export_manifest import (
    ExportFileEntry,
    ExportManifest,
    ExportSourceType,
    export_manifest_json,
)
from cryoopt.application.runtime_environment import (
    EXPORT_DEPENDENCIES,
    current_environment,
)
from cryoopt.contracts.diff import ScenarioDiff
from cryoopt.contracts.run import AnalysisRun, EngineIdentity
from cryoopt.io.diff_csv import diff_csv_files
from cryoopt.io.diff_json import (
    DiffJsonError,
    load_scenario_diff,
)
from cryoopt.io.run_csv import run_csv_files
from cryoopt.io.run_json import RunJsonError, load_analysis_run, read_run_bytes
from cryoopt.version import __version__

type FigureFormat = Literal["png", "svg"]


def export_result_file(
    result_path: str | Path,
    output_directory: str | Path,
    *,
    figure_formats: tuple[str, ...] = (),
) -> ExportManifest:
    source = Path(result_path)
    destination = Path(output_directory)
    formats = _normalize_formats(figure_formats)
    document = _load_document(source)
    return _export_document(document, destination, formats, source=source)


def export_result_bytes(
    data: bytes,
    output_directory: str | Path,
    *,
    figure_formats: tuple[str, ...] = (),
) -> ExportManifest:
    """Verify a sealed in-memory result and export without a source file or analysis."""
    formats = _normalize_formats(figure_formats)
    document = _load_document_bytes(data)
    return _export_document(document, Path(output_directory), formats)


def _export_document(
    document: AnalysisRun | ScenarioDiff,
    destination: Path,
    formats: tuple[FigureFormat, ...],
    *,
    source: Path | None = None,
) -> ExportManifest:
    check_export_destination(source, destination)
    files = _export_files(document, formats)
    manifest = _manifest(document, formats, files)
    publish_export_bundle(destination, files, manifest)
    return manifest


def _load_document(path: Path) -> AnalysisRun | ScenarioDiff:
    try:
        data = read_run_bytes(path)
    except (OSError, RunJsonError) as exc:
        raise ResultExportError(
            ExportErrorKind.INVALID_RESULT,
            "EXPORT_ARTIFACT_INVALID",
            "source file could not be read as a bounded result",
        ) from exc
    return _load_document_bytes(data)


def _load_document_bytes(data: bytes) -> AnalysisRun | ScenarioDiff:
    try:
        return load_analysis_run(data)
    except RunJsonError:
        try:
            return load_scenario_diff(data)
        except DiffJsonError as exc:
            raise ResultExportError(
                ExportErrorKind.INVALID_RESULT,
                "EXPORT_ARTIFACT_INVALID",
                "source must be a saved run or scenario diff",
            ) from exc


def _normalize_formats(formats: tuple[str, ...]) -> tuple[FigureFormat, ...]:
    normalized = tuple(sorted(set(formats)))
    if any(item not in {"png", "svg"} for item in normalized):
        raise ResultExportError(
            ExportErrorKind.RENDER,
            "EXPORT_FIGURE_FORMAT_INVALID",
            "figure formats must contain only png or svg",
        )
    result: list[FigureFormat] = []
    for item in normalized:
        if item == "png":
            result.append("png")
        elif item == "svg":
            result.append("svg")
    return tuple(result)


def _export_files(
    document: AnalysisRun | ScenarioDiff,
    formats: tuple[FigureFormat, ...],
) -> tuple[BundleFile, ...]:
    if isinstance(document, AnalysisRun):
        files = [
            BundleFile(item.name, item.data, "text/csv; charset=utf-8")
            for item in (*run_csv_files(document), stage_contributors_csv(document))
        ]
        files.extend(_run_figure_files(document, formats))
    else:
        if formats:
            raise ResultExportError(
                ExportErrorKind.RENDER,
                "EXPORT_COMPARISON_FIGURES_UNSUPPORTED",
                "export schema v1 only supports CSV for scenario diffs",
            )
        files = [
            BundleFile(item.name, item.data, "text/csv; charset=utf-8")
            for item in diff_csv_files(document)
        ]
    return validated_bundle_files(files)


def _run_figure_files(
    run: AnalysisRun, formats: tuple[FigureFormat, ...]
) -> tuple[BundleFile, ...]:
    if not formats:
        return ()
    try:
        from cryoopt.visualization import render_run_figures

        rendered = render_run_figures(run, formats=formats)
        return tuple(
            BundleFile(item.name, item.data, item.media_type) for item in rendered
        )
    except Exception as exc:
        raise ResultExportError(
            ExportErrorKind.RENDER,
            "EXPORT_RENDER_FAILED",
            "run figures could not be rendered",
        ) from exc


def _manifest(
    document: AnalysisRun | ScenarioDiff,
    formats: tuple[FigureFormat, ...],
    files: tuple[BundleFile, ...],
) -> ExportManifest:
    entries = tuple(
        ExportFileEntry(
            filename=item.name,
            media_type=item.media_type,
            byte_size=len(item.data),
            sha256=_digest(item.data),
        )
        for item in files
    )
    if isinstance(document, AnalysisRun):
        return ExportManifest(
            export_schema_version=1,
            artifact_type=ExportSourceType.ANALYSIS_RUN,
            project_id=document.input.project_id,
            project_fingerprint=document.input.project_fingerprint,
            artifact_hash=document.checksum,
            exporter=EngineIdentity(package_version=__version__),
            environment=current_environment(EXPORT_DEPENDENCIES),
            requested_figure_formats=formats,
            files=entries,
            scenario_id=document.input.scenario_id,
            scenario_fingerprint=document.input.input_fingerprint,
            result_fingerprint=document.result_fingerprint,
        )
    return ExportManifest(
        export_schema_version=1,
        artifact_type=ExportSourceType.SCENARIO_COMPARISON,
        project_id=document.project_id,
        project_fingerprint=document.project_fingerprint,
        artifact_hash=document.checksum,
        exporter=EngineIdentity(package_version=__version__),
        environment=current_environment(EXPORT_DEPENDENCIES),
        requested_figure_formats=formats,
        files=entries,
        comparison_fingerprint=document.diff_fingerprint,
    )


def _digest(data: bytes) -> str:
    return f"sha256:{hashlib.sha256(data).hexdigest()}"


__all__ = [
    "ExportErrorKind",
    "ExportManifest",
    "ResultExportError",
    "export_manifest_json",
    "export_result_bytes",
    "export_result_file",
]
