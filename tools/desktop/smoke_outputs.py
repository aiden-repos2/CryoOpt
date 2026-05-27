"""Frozen-package analysis, font, PDF, persistence and recovery checks."""

from dataclasses import dataclass
from pathlib import Path

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.application.report_export import export_report_pdf
from cryoopt.contracts.run import AnalysisRun
from cryoopt.gui.project_storage import save_project
from cryoopt.gui.recovery_store import make_recovery, read_recovery, write_draft
from cryoopt.io.run_json import analysis_run_json, load_analysis_run
from cryoopt.reporting.compose import compose_report
from cryoopt.reporting.document import ReportDocument
from cryoopt.visualization.run_views import run_views
from cryoopt.visualization.view_renderer import render_view_png


@dataclass(frozen=True)
class SmokeOutputs:
    document: ReportDocument
    result_fingerprint: str
    pdf_hash: str
    section_count: int


def create_outputs(
    run: AnalysisRun, data: bytes, output: Path, *, source_path: Path | None = None
) -> SmokeOutputs:
    reference = analyze_project_bytes(
        data,
        source_path=source_path,
        source_name=source_path.name if source_path is not None else "project.json",
        scenario_id=run.input.scenario_id,
    )
    if (
        not isinstance(reference, AnalysisRun)
        or reference.result_fingerprint != run.result_fingerprint
    ):
        raise ValueError("desktop/API result fingerprints differ")
    encoded = analysis_run_json(run)
    if load_analysis_run(encoded).checksum != run.checksum:
        raise ValueError("frozen run persistence did not round trip")
    (output / "analysis-run.json").write_bytes(encoded)
    save_project(data, output / "saved-project.json")
    recovery = make_recovery("12345678-1234-4234-8234-123456789abc", data, None, None)
    write_draft(output / "recovery.cryodraft", recovery, overwrite=False)
    if read_recovery(output / "recovery.cryodraft").data != recovery.data:
        raise ValueError("frozen recovery did not round trip")
    for index, view in enumerate(run_views(run)):
        (output / f"view-{index}.png").write_bytes(render_view_png(view))
    document = compose_report(run)
    pdf = export_report_pdf(document, output / "report.pdf")
    return SmokeOutputs(
        document, run.result_fingerprint, pdf.pdf_hash, len(document.sections)
    )
