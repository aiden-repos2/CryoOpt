"""Offline PDF rendering of an already composed report and figure bytes."""

from collections.abc import Mapping
from io import BytesIO
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.platypus import Image, KeepTogether, PageBreak, SimpleDocTemplate, Spacer

from cryoopt.reporting.document import ReportDocument, ReportError
from cryoopt.reporting.pdf_styles import paragraph, report_styles
from cryoopt.reporting.pdf_tables import audit_table, view_table
from cryoopt.version import RELEASE_NAME


class _PageLimitError(RuntimeError):
    """Single-argument error compatible with ReportLab's exception annotation."""


def render_report_pdf(document: ReportDocument, figures: Mapping[str, bytes]) -> bytes:
    expected = {
        figure.figure_id for section in document.sections for figure in section.figures
    }
    if set(figures) != expected:
        raise ReportError(
            "REPORT_FIGURE_MISMATCH", "figure assets must match the report exactly"
        )
    output = BytesIO()
    semantic_hash = document.semantic_hash
    try:
        styles = report_styles()
        pdf = SimpleDocTemplate(
            output,
            pagesize=A4,
            rightMargin=42,
            leftMargin=42,
            topMargin=42,
            bottomMargin=43,
            title="CryoOpt engineering report",
            author="CryoOpt",
            subject=semantic_hash,
            creator=RELEASE_NAME,
            invariant=1,
        )
        story: list[Any] = []
        for index, section in enumerate(document.sections):
            if index:
                story.append(
                    PageBreak()
                    if document.report_schema_version == 1
                    else Spacer(1, 14)
                )
            else:
                story.append(paragraph(RELEASE_NAME, styles["title"]))
                story.append(
                    paragraph(
                        "Optimization report"
                        if document.report_schema_version == 2
                        else "Conceptual engineering report",
                        styles["subheading"],
                    )
                )
                story.append(
                    paragraph(
                        "Model estimates only. This report does not validate the "
                        "model or certify hardware performance.",
                        styles["status"],
                    )
                )
            story.append(
                paragraph(f"{section.section_id}. {section.title}", styles["heading"])
            )
            if section.statuses:
                labels = tuple(
                    dict.fromkeys(
                        f"{tag.name}: {tag.value}" for tag in section.statuses
                    )
                )
                story.append(paragraph(" | ".join(labels), styles["status"]))
            for note in section.notes:
                story.append(paragraph(note, styles["body"]))
            for table in section.tables:
                story.extend(view_table(table, styles, pdf.width))
            for citation in section.citations:
                story.extend(view_table(citation.table, styles, pdf.width))
                story.append(
                    paragraph(
                        f"{citation.citation_id}: {len(citation.bindings)} "
                        "source binding(s), listed in the audit appendix.",
                        styles["small"],
                    )
                )
            for figure in section.figures:
                block = [paragraph(figure.view.title, styles["subheading"])]
                picture = Image(BytesIO(figures[figure.figure_id]))
                scale = min(pdf.width / picture.imageWidth, 330 / picture.imageHeight)
                picture.drawWidth = picture.imageWidth * scale
                picture.drawHeight = picture.imageHeight * scale
                block.append(picture)
                block.append(
                    paragraph(
                        f"Figure: {figure.figure_id}; "
                        f"source: {figure.view.source_checksum}",
                        styles["small"],
                    )
                )
                block.extend(
                    paragraph(note, styles["body"]) for note in figure.view.notices
                )
                block.append(Spacer(1, 10))
                story.append(KeepTogether(block))
            if document.report_schema_version == 1 and section.section_id == "12":
                story.extend(audit_table(document, styles, pdf.width))

        def footer(canvas: Any, doc: Any) -> None:
            if doc.page > document.policy.max_pages:
                raise _PageLimitError("report exceeds its page limit")
            canvas.saveState()
            canvas.setFont("CryoReport", 6)
            canvas.setFillColor(colors.HexColor("#536779"))
            canvas.drawString(
                42, 27, "CryoOpt | Conceptual estimate | " + semantic_hash[:27]
            )
            canvas.drawRightString(A4[0] - 42, 27, f"Page {doc.page}")
            canvas.restoreState()

        pdf.build(story, onFirstPage=footer, onLaterPages=footer)
    except _PageLimitError as exc:
        raise ReportError(
            "REPORT_LIMIT_EXCEEDED", "report exceeds its page limit"
        ) from exc
    except ReportError:
        raise
    except Exception as exc:
        raise ReportError(
            "REPORT_RENDER_FAILED", "PDF rendering failed; no output was published"
        ) from exc
    data = output.getvalue()
    if len(data) > document.policy.max_pdf_bytes:
        raise ReportError("REPORT_LIMIT_EXCEEDED", "report exceeds its PDF byte limit")
    return data
