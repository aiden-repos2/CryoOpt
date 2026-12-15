"""Real PDF extraction plus transactional publication failure coverage."""

from dataclasses import replace
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest

from cryoopt import analyze_project_bytes
from cryoopt.application.report_export import export_report_pdf
from cryoopt.contracts.run import AnalysisRun
from cryoopt.reporting import ReportError, ReportPolicy, compose_report
from cryoopt.reporting.document import SECTION_TITLES, ReportDocument
from cryoopt.version import RELEASE_NAME


@pytest.fixture
def pdf_document(reference_bytes: bytes) -> ReportDocument:
    run = analyze_project_bytes(reference_bytes)
    assert isinstance(run, AnalysisRun)
    return compose_report(run, policy=ReportPolicy(include_figures=False))


def test_pdf_contains_every_section_and_source_identity(
    pdf_document: ReportDocument,
) -> None:
    pytest.importorskip("reportlab")
    pypdf = pytest.importorskip("pypdf")
    from cryoopt.reporting.pdf_backend import render_report_pdf

    data = render_report_pdf(pdf_document, {})
    reader = pypdf.PdfReader(BytesIO(data))
    text = "\n".join(page.extract_text() for page in reader.pages)
    for title in SECTION_TITLES:
        assert title in text
    assert RELEASE_NAME in text
    assert reader.metadata.creator == RELEASE_NAME
    assert "does not validate the model or certify hardware performance" in " ".join(
        text.split()
    )
    evidence = next(
        tag.value
        for tag in pdf_document.sections[0].statuses
        if tag.name == "evidence_status"
    )
    assert f"evidence_status: {evidence}" in text
    assert pdf_document.sources[0].checksum in "".join(text.split())
    assert pdf_document.semantic_hash == reader.metadata.subject
    assert len(reader.pages) >= 12
    configuration_page = next(
        page.extract_text()
        for page in reader.pages
        if "3. System configuration and inputs" in page.extract_text()
    )
    assert "Selected scenario inputs" in configuration_page
    assert "[r1] scenario_id" in configuration_page
    assert all(
        "/FontFile2" in font.get_object()["/FontDescriptor"].get_object()
        for page in reader.pages
        for font in page["/Resources"]["/Font"].values()
        if "/FontDescriptor" in font.get_object()
    )


def test_pdf_limits_and_missing_figures(pdf_document: ReportDocument) -> None:
    pytest.importorskip("reportlab")
    from cryoopt.reporting.pdf_backend import render_report_pdf

    with pytest.raises(ReportError) as caught:
        render_report_pdf(pdf_document, {"unexpected": b"x"})
    assert caught.value.code == "REPORT_FIGURE_MISMATCH"
    for policy in (
        ReportPolicy(include_figures=False, max_pages=1),
        ReportPolicy(include_figures=False, max_pdf_bytes=1),
    ):
        with pytest.raises(ReportError) as limit:
            render_report_pdf(replace(pdf_document, policy=policy), {})
        assert limit.value.code == "REPORT_LIMIT_EXCEEDED"


def test_atomic_pdf_refuses_existing_and_symlink(
    pdf_document: ReportDocument,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "cryoopt.application.report_export._render", lambda _: b"%PDF-test"
    )
    path = tmp_path / "report.pdf"
    result = export_report_pdf(pdf_document, path)
    assert result.byte_size == 9 and result.semantic_hash == pdf_document.semantic_hash
    with pytest.raises(ReportError) as caught:
        export_report_pdf(pdf_document, path)
    assert caught.value.code == "REPORT_OUTPUT_EXISTS"
    alias = tmp_path / "alias.pdf"
    alias.symlink_to(path)
    with pytest.raises(ReportError):
        export_report_pdf(pdf_document, alias, overwrite=True)
    assert path.read_bytes() == b"%PDF-test"


def test_atomic_pdf_preserves_existing_on_failure(
    pdf_document: ReportDocument,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "cryoopt.application.report_export._render", lambda _: b"%PDF-original"
    )
    path = tmp_path / "report.pdf"
    export_report_pdf(pdf_document, path)

    def fail(*args: Any, **kwargs: Any) -> Any:
        raise OSError("simulated full device")

    monkeypatch.setattr("cryoopt.application.report_export.os.replace", fail)
    with pytest.raises(ReportError) as caught:
        export_report_pdf(pdf_document, path, overwrite=True)
    assert caught.value.code == "REPORT_WRITE_FAILED"
    assert path.read_bytes() == b"%PDF-original"
    assert list(tmp_path.iterdir()) == [path]


def test_non_overwrite_race_cannot_replace_other_writer(
    pdf_document: ReportDocument,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "report.pdf"

    def late_writer(_: ReportDocument) -> bytes:
        path.write_bytes(b"other writer")
        return b"%PDF-new"

    monkeypatch.setattr("cryoopt.application.report_export._render", late_writer)
    with pytest.raises(ReportError) as caught:
        export_report_pdf(pdf_document, path)
    assert caught.value.code == "REPORT_OUTPUT_EXISTS"
    assert path.read_bytes() == b"other writer"


def test_real_pdf_export_includes_reference_figures(
    reference_bytes: bytes,
    tmp_path: Path,
) -> None:
    pytest.importorskip("reportlab")
    pypdf = pytest.importorskip("pypdf")
    run = analyze_project_bytes(reference_bytes)
    assert isinstance(run, AnalysisRun)
    document = compose_report(run)
    result = export_report_pdf(document, tmp_path / "figures.pdf")
    reader = pypdf.PdfReader(result.path)
    assert result.byte_size > 50_000
    assert any(page.images for page in reader.pages)
    assert reader.metadata.subject == document.semantic_hash


def test_invalid_output_and_bad_figure_assets(
    reference_bytes: bytes,
    pdf_document: ReportDocument,
    tmp_path: Path,
) -> None:
    for path in (tmp_path / "file.txt", tmp_path / "missing" / "report.pdf"):
        with pytest.raises(ReportError) as caught:
            export_report_pdf(pdf_document, path)
        assert caught.value.code == "REPORT_OUTPUT_INVALID"
    pytest.importorskip("reportlab")
    from cryoopt.reporting.pdf_backend import render_report_pdf

    run = analyze_project_bytes(reference_bytes)
    assert isinstance(run, AnalysisRun)
    document = compose_report(run)
    assets = {
        item.figure_id: b"not an image"
        for section in document.sections
        for item in section.figures
    }
    with pytest.raises(ReportError) as caught:
        render_report_pdf(document, assets)
    assert caught.value.code == "REPORT_RENDER_FAILED"
