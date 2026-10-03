"""Transactional publication of saved optimization tables, report and plots."""

import hashlib
import json
from pathlib import Path
from typing import Literal

from cryoopt.application.export_bundle import (
    BundleFile,
    ExportErrorKind,
    ResultExportError,
    check_export_destination,
    publish_export_bundle_bytes,
    validated_bundle_files,
)
from cryoopt.application.optimization_study_validation import verify_optimization_study
from cryoopt.application.optimization_workflow import OptimizationStudy
from cryoopt.contracts.export import ExportFileEntry
from cryoopt.contracts.optimization_export import OptimizationExportManifest
from cryoopt.fingerprint_encoding import canonical_json_fingerprint
from cryoopt.io.optimization_csv import optimization_csv
from cryoopt.reporting.document import ReportPolicy
from cryoopt.reporting.optimization_report import compose_optimization_report
from cryoopt.visualization.optimization_figure import render_pareto_figure
from cryoopt.visualization.optimization_views import optimization_views

type FigureFormat = Literal["png", "svg"]
_DEFAULT_POLICY = ReportPolicy()


def export_optimization_study(
    study: OptimizationStudy,
    output_dir: str | Path,
    *,
    figure_formats: tuple[str, ...] = (),
    include_pdf: bool = False,
    policy: ReportPolicy = _DEFAULT_POLICY,
) -> OptimizationExportManifest:
    """Check the study and export its tables, figures and reports."""
    if type(include_pdf) is not bool:
        raise ValueError("include_pdf must be bool")
    formats = _formats(figure_formats)
    try:
        verify_optimization_study(study)
    except ValueError as exc:
        raise ResultExportError(
            ExportErrorKind.INVALID_RESULT,
            "EXPORT_OPTIMIZATION_INVALID",
            "optimization study did not pass saved-source verification",
        ) from exc
    destination = Path(output_dir)
    check_export_destination(None, destination)
    run_map = {run.run_id: run for run in study.runs}
    report = compose_optimization_report(
        study.problem, study.result, run_map, policy=policy
    )
    files = [
        BundleFile(item.name, item.data, "text/csv; charset=utf-8")
        for item in optimization_csv(study.problem, study.result, run_map)
    ]
    files.append(
        BundleFile(
            "optimization_report.json",
            report.to_json().encode("utf-8"),
            "application/json",
        )
    )
    figures: dict[str, bytes] = {}
    if len(study.problem.objectives) > 1:
        pareto = optimization_views(study.problem, study.result, run_map)[1]
        if include_pdf and any(
            figure.figure_id == "optimization-pareto"
            for section in report.sections
            for figure in section.figures
        ):
            figures["optimization-pareto"] = render_pareto_figure(pareto, "png").data
        for output_format in formats:
            figure = render_pareto_figure(pareto, output_format)
            files.append(BundleFile(figure.name, figure.data, figure.media_type))
    elif formats:
        raise ResultExportError(
            ExportErrorKind.RENDER,
            "EXPORT_OPTIMIZATION_FIGURE_UNAVAILABLE",
            "Pareto figures require two or three objectives",
        )
    if include_pdf:
        try:
            from cryoopt.reporting.pdf_backend import render_report_pdf
        except ModuleNotFoundError as exc:
            if exc.name != "reportlab" and not (exc.name or "").startswith(
                "reportlab."
            ):
                raise
            raise ResultExportError(
                ExportErrorKind.RENDER,
                "EXPORT_OPTIMIZATION_PDF_DEPENDENCY_MISSING",
                "PDF export requires the optional cryoopt[pdf] extra",
            ) from exc

        try:
            pdf = render_report_pdf(report, figures)
        except ValueError as exc:
            raise ResultExportError(
                ExportErrorKind.RENDER,
                "EXPORT_OPTIMIZATION_REPORT_FAILED",
                "optimization PDF could not be rendered",
            ) from exc
        files.append(BundleFile("optimization_report.pdf", pdf, "application/pdf"))
    ordered = validated_bundle_files(files)
    manifest = OptimizationExportManifest(
        export_schema_version=1,
        artifact_type="optimization_study",
        problem_id=study.problem.problem_id,
        problem_fingerprint=study.result.problem_fingerprint,
        result_id=study.result.result_id,
        result_artifact_hash=study.result.checksum,
        result_fingerprint=study.result.result_fingerprint,
        completion_status=study.result.completion_status,
        report_semantic_hash=report.semantic_hash,
        requested_figure_formats=formats,
        files=tuple(
            ExportFileEntry(
                filename=item.name,
                media_type=item.media_type,
                byte_size=len(item.data),
                sha256=_digest(item.data),
            )
            for item in ordered
        ),
    )
    manifest_data = _manifest_json(manifest)
    publish_export_bundle_bytes(destination, ordered, manifest_data)
    return manifest


def verify_optimization_export(
    output_dir: str | Path,
) -> OptimizationExportManifest:
    """Verify every published file against the dedicated manifest."""
    directory = Path(output_dir)
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("optimization export directory is unavailable")
    manifest_path = directory / "manifest.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError("optimization export manifest is unavailable")
    if manifest_path.stat().st_size > 2_000_000:
        raise ValueError("optimization export manifest exceeds its size limit")
    manifest = OptimizationExportManifest.model_validate_json(
        manifest_path.read_bytes(), strict=True
    )
    expected = {"manifest.json", *(item.filename for item in manifest.files)}
    members = tuple(directory.iterdir())
    if {item.name for item in members} != expected or any(
        item.is_symlink() or not item.is_file() for item in members
    ):
        raise ValueError("optimization export files differ from manifest")
    for entry in manifest.files:
        path = directory / entry.filename
        if (
            path.stat().st_size != entry.byte_size
            or _digest(path.read_bytes()) != entry.sha256
        ):
            raise ValueError("optimization export file differs from manifest")
    report = json.loads((directory / "optimization_report.json").read_text("utf-8"))
    if canonical_json_fingerprint(report) != manifest.report_semantic_hash:
        raise ValueError("optimization report identity differs from manifest")
    return manifest


def _formats(formats: tuple[str, ...]) -> tuple[FigureFormat, ...]:
    ordered = tuple(sorted(set(formats)))
    if any(item not in {"png", "svg"} for item in ordered):
        raise ValueError("figure formats must contain only png or svg")
    result: list[FigureFormat] = []
    for item in ordered:
        if item == "png":
            result.append("png")
        elif item == "svg":
            result.append("svg")
    return tuple(result)


def _manifest_json(manifest: OptimizationExportManifest) -> bytes:
    return json.dumps(
        manifest.model_dump(mode="json", exclude_none=True),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _digest(data: bytes) -> str:
    return f"sha256:{hashlib.sha256(data).hexdigest()}"


__all__ = [
    "OptimizationExportManifest",
    "export_optimization_study",
    "verify_optimization_export",
]
