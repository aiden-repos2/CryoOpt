"""Build report sections shared by the preview and PDF."""

import json
from dataclasses import asdict, dataclass

from cryoopt.fingerprint_encoding import canonical_json_fingerprint
from cryoopt.visualization.view_types import SourceRef, StatusTag, ViewSpec

SECTION_TITLES = (
    "Identity and status",
    "Results and limitations",
    "System configuration and inputs",
    "Assumptions and diagnostics",
    "Stage budgets and bottleneck",
    "Complete contribution ledger",
    "Cable properties",
    "Scenario differences",
    "Reference figures",
    "Models, policies, constants and software",
    "Sources, evidence and rights",
    "Source-path audit appendix",
)
OPTIMIZATION_SECTION_TITLES = (
    "Optimization identity and status",
    "Decisions and constraints",
    "Candidate outcomes and solutions",
    "Evidence, assumptions and limits",
)


class ReportError(ValueError):
    """A report could not be prepared or rendered."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class ReportPolicy:
    include_authored_text: bool = False
    include_figures: bool = True
    temperature_unit: str = "K"
    max_cells: int = 100_000
    max_pages: int = 500
    max_pdf_bytes: int = 100 * 1024 * 1024

    def __post_init__(self) -> None:
        if not isinstance(self.temperature_unit, str) or self.temperature_unit not in {
            "K",
            "mK",
        }:
            raise ReportError(
                "REPORT_POLICY_INVALID", "temperature display supports K or mK"
            )
        for value in (self.include_authored_text, self.include_figures):
            if type(value) is not bool:
                raise ReportError("REPORT_POLICY_INVALID", "report flags must be bool")
        for limit in (self.max_cells, self.max_pages, self.max_pdf_bytes):
            if type(limit) is not int or limit < 1:
                raise ReportError(
                    "REPORT_POLICY_INVALID", "report limits must be positive"
                )


@dataclass(frozen=True, slots=True)
class ReportSource:
    checksum: str
    source_kind: str
    result_fingerprint: str


@dataclass(frozen=True, slots=True)
class ReportFigure:
    figure_id: str
    view: ViewSpec
    metric_id: str | None = None


@dataclass(frozen=True, slots=True)
class ReportCitation:
    citation_id: str
    table: ViewSpec
    bindings: tuple[SourceRef, ...]


@dataclass(frozen=True, slots=True)
class ReportSection:
    section_id: str
    title: str
    tables: tuple[ViewSpec, ...] = ()
    figures: tuple[ReportFigure, ...] = ()
    notes: tuple[str, ...] = ()
    statuses: tuple[StatusTag, ...] = ()
    citations: tuple[ReportCitation, ...] = ()


@dataclass(frozen=True, slots=True)
class ReportAuditEntry:
    item_id: str
    source: SourceRef


@dataclass(frozen=True, slots=True)
class ReportDocument:
    sources: tuple[ReportSource, ...]
    sections: tuple[ReportSection, ...]
    policy: ReportPolicy
    audit: tuple[ReportAuditEntry, ...] = ()
    report_schema_version: int = 1

    @property
    def semantic_hash(self) -> str:
        return canonical_json_fingerprint(json.loads(self.to_json()))

    def to_json(self) -> str:
        return json.dumps(
            asdict(self), ensure_ascii=False, sort_keys=True, allow_nan=False
        )

    def __post_init__(self) -> None:
        if self.report_schema_version not in (1, 2) or not self.sources:
            raise ReportError(
                "REPORT_DOCUMENT_INVALID", "report requires versioned sources"
            )
        expected_titles = (
            SECTION_TITLES
            if self.report_schema_version == 1
            else OPTIMIZATION_SECTION_TITLES
        )
        if tuple(item.title for item in self.sections) != expected_titles:
            raise ReportError(
                "REPORT_DOCUMENT_INVALID", "report sections do not match its schema"
            )
        if tuple(item.section_id for item in self.sections) != tuple(
            map(str, range(1, len(expected_titles) + 1))
        ):
            raise ReportError(
                "REPORT_DOCUMENT_INVALID", "report section IDs must be ordered"
            )
        sources = {item.checksum: item for item in self.sources}
        if len(sources) != len(self.sources):
            raise ReportError(
                "REPORT_DOCUMENT_INVALID", "report source identities must be unique"
            )
        figure_ids = [
            item.figure_id for section in self.sections for item in section.figures
        ]
        if len(figure_ids) != len(set(figure_ids)):
            raise ReportError(
                "REPORT_DOCUMENT_INVALID", "report figure IDs must be unique"
            )
        views = tuple(
            view
            for section in self.sections
            for view in (
                *section.tables,
                *(item.view for item in section.figures),
                *(item.table for item in section.citations),
            )
        )
        for view in views:
            source = sources.get(view.source_checksum)
            if (
                source is None
                or view.source_result_fingerprint != source.result_fingerprint
            ):
                raise ReportError(
                    "REPORT_DOCUMENT_INVALID",
                    "view source identity does not match the report",
                )
            if any(
                cell.source.checksum
                not in (
                    {source.checksum}
                    if self.report_schema_version == 1
                    else sources.keys()
                )
                for row in view.rows
                for cell in row.cells
            ):
                raise ReportError(
                    "REPORT_DOCUMENT_INVALID", "cell source file is unknown"
                )
        if any(item.source.checksum not in sources for item in self.audit):
            raise ReportError(
                "REPORT_DOCUMENT_INVALID", "audit refers to an unknown source"
            )
        cells = sum(len(row.cells) for view in views for row in view.rows)
        if cells > self.policy.max_cells:
            raise ReportError("REPORT_LIMIT_EXCEEDED", "report exceeds its cell limit")
