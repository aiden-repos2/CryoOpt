"""Filter project notes and restricted fields before composing a report."""

import re
from dataclasses import replace

from cryoopt.reporting.document import ReportPolicy
from cryoopt.reporting.source_disclosure import inside_record
from cryoopt.visualization.view_types import DisplayCell, ViewSpec

PRIVATE_KEYS = frozenset(
    {
        "resource_path",
        "source_name",
        "extensions",
        "display_preferences",
        "context",
    }
)
PROSE_KEYS = frozenset(
    {
        "title",
        "name",
        "description",
        "authors",
        "affiliation",
        "source_note",
        "intended_use",
        "load_zero_reference",
        "origin_note",
        "source_conditions",
        "assumption_notes",
        "validity_conditions",
        "held_constant_conditions",
        "applicability_note",
        "message",
        "remedy",
        "note",
        "citation",
        "organization",
        "publisher",
        "url",
        "locator",
        "copyright_holder",
        "attribution",
        "conditions",
        "reviewer",
        "subject",
        "material_grade",
        "connector_notes",
        "omissions",
        "thermalization_assumptions",
        "attenuation_conditions",
        "geometry_description",
        "property_name",
        "distribution",
        "correlation_group",
    }
)
_SENSITIVE = re.compile(
    r"(?:file:[/]{2}|(?:^|\s)/(?!/)[^\s]+|(?<![A-Za-z0-9])[A-Za-z]:[\\/]|"
    r"(?:password|secret|token|api[_-]?key)\s*[:=]|https?://[^\s/]+@)",
    re.I,
)


def private_path(path: str) -> bool:
    return bool(set(path.split("/")) & PRIVATE_KEYS)


def disclose_cell(cell: DisplayCell, policy: ReportPolicy) -> DisplayCell:
    keys = set(cell.source.path.split("/"))
    prose = bool(keys & PROSE_KEYS)
    diagnostic_pointer = cell.source.path.startswith(
        "/diagnostics/"
    ) and cell.source.path.endswith("/path")
    sensitive = (
        isinstance(cell.raw_value, str)
        and bool(_SENSITIVE.search(cell.raw_value))
        and not diagnostic_pointer
    )
    if (
        private_path(cell.source.path)
        or sensitive
        or (prose and not policy.include_authored_text)
    ):
        return replace(
            cell,
            raw_value=None,
            display_value=None,
            display_text="[omitted by disclosure policy]",
        )
    return cell


def disclose_view(
    view: ViewSpec,
    policy: ReportPolicy,
    *,
    restricted_paths: tuple[str, ...] = (),
) -> ViewSpec:
    raw_record = False
    rows = []
    for row in view.rows:
        cells = []
        for cell in row.cells:
            disclosed = disclose_cell(cell, policy)
            if view.kind != "table" and inside_record(
                cell.source.path, restricted_paths
            ):
                raw_record = True
                disclosed = replace(
                    disclosed,
                    raw_value=None,
                    display_value=None,
                    display_text="[source data omitted by disclosure policy]",
                )
            cells.append(disclosed)
        rows.append(replace(row, cells=tuple(cells)))
    notices = view.notices
    if raw_record:
        notices += (
            "Resolved catalog or restricted curve/domain data are omitted by policy; "
            "recorded operating points are unchanged.",
        )
    return replace(view, rows=tuple(rows), notices=notices)
