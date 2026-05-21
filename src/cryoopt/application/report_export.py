"""Optional PDF rendering and atomic, explicitly authorized publication."""

import hashlib
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from cryoopt.reporting.document import ReportDocument, ReportError


@dataclass(frozen=True, slots=True)
class ReportExportResult:
    path: Path
    semantic_hash: str
    pdf_hash: str
    byte_size: int


def export_report_pdf(
    document: ReportDocument,
    output_path: str | Path,
    *,
    overwrite: bool = False,
) -> ReportExportResult:
    """Render this exact preview document; never reload projects or rerun science."""
    path = Path(output_path)
    if type(overwrite) is not bool:
        raise ReportError(
            "REPORT_OUTPUT_INVALID", "overwrite authorization must be bool"
        )
    if path.suffix.lower() != ".pdf" or not path.parent.is_dir():
        raise ReportError(
            "REPORT_OUTPUT_INVALID",
            "output requires a PDF filename and an existing parent directory",
        )
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ReportError(
            "REPORT_OUTPUT_INVALID", "output must not be a symlink or a directory"
        )
    if path.exists() and not overwrite:
        raise ReportError(
            "REPORT_OUTPUT_EXISTS",
            "existing output requires explicit overwrite authorization",
        )
    data = _render(document)
    temporary: Path | None = None
    try:
        descriptor, name = tempfile.mkstemp(
            prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
        )
        temporary = Path(name)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if overwrite:
            if path.is_symlink():
                raise ReportError(
                    "REPORT_OUTPUT_INVALID", "output changed to a symlink"
                )
            os.replace(temporary, path)
        else:
            os.link(temporary, path)
    except FileExistsError as exc:
        raise ReportError(
            "REPORT_OUTPUT_EXISTS", "output was created by another writer"
        ) from exc
    except OSError as exc:
        raise ReportError(
            "REPORT_WRITE_FAILED",
            "PDF could not be published; existing output was preserved",
        ) from exc
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return ReportExportResult(
        path,
        document.semantic_hash,
        f"sha256:{hashlib.sha256(data).hexdigest()}",
        len(data),
    )


def _render(document: ReportDocument) -> bytes:
    try:
        from cryoopt.reporting.pdf_backend import render_report_pdf
        from cryoopt.visualization.view_renderer import render_view_png

        figures = {
            item.figure_id: render_view_png(item.view, metric_id=item.metric_id)
            for section in document.sections
            for item in section.figures
        }
        return render_report_pdf(document, figures)
    except ReportError:
        raise
    except ImportError as exc:
        raise ReportError(
            "REPORT_DEPENDENCY_MISSING",
            "PDF export requires the cryoopt[pdf] optional dependencies",
        ) from exc
    except Exception as exc:
        raise ReportError(
            "REPORT_RENDER_FAILED", "report figures could not be rendered"
        ) from exc


__all__ = ["ReportExportResult", "export_report_pdf"]
