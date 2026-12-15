"""Decision summaries expose failures early and retain exact saved source fields."""

import json
from copy import deepcopy
from io import BytesIO
from typing import Any

import pytest

from cryoopt import analyze_project_bytes, compare_project_execution_bytes
from cryoopt.application.diff_execution import DiffExecution
from cryoopt.constants import PHYSICAL_CONSTANTS_VERSION_V2
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.reporting import ReportPolicy, compose_diff_report, compose_report
from cryoopt.visualization.diff_views import diff_views
from cryoopt.visualization.run_views import run_views
from cryoopt.visualization.view_cells import pointer_value
from cryoopt.visualization.view_plot_data import row_cell
from cryoopt.visualization.view_types import ViewSpec


def _project(reference_bytes: bytes) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(reference_bytes)
    document["schema_version"] = 2
    document["model_policy"]["physical_constants_version"] = (
        PHYSICAL_CONSTANTS_VERSION_V2
    )
    document["model_policy"]["model_versions"]["SM-CST-001"] = "1.0.0"
    document["model_policy"]["model_versions"].pop("SM-CND-001")
    scenario = document["scenarios"][0]
    scenario["system"]["thermal_paths"] = []
    scenario["system"]["heat_sources"][0]["power"]["value"] = 0.0046
    scenario["analysis_settings"]["reserve_threshold"] = 0.25
    scenario["operating_case"] = {
        "case_id": "nominal",
        "workload_id": "lab-workload",
        "kind": "nominal",
        "required_for_design": True,
        "required_stage_ids": ["stage-4k"],
        "required_study_constraints": ["reserve"],
    }
    scenario["study"] = {
        "cost": {
            "currency": "USD",
            "price_year": 2026,
            "horizon_years": 5,
            "line_items": [
                {
                    "item_id": "hardware",
                    "category": "capital",
                    "amount": 100,
                    "description": "Synthetic quote",
                    "source_kind": "engineering_assumption",
                    "source_note": "Synthetic summary fixture",
                }
            ],
        }
    }
    return document


def _run(document: dict[str, Any]) -> AnalysisRunV2:
    run = analyze_project_bytes(json.dumps(document).encode())
    assert isinstance(run, AnalysisRunV2)
    return run


def _mapped(document: Any, views: tuple[ViewSpec, ...]) -> None:
    saved = document.model_dump(mode="json", exclude_none=False)
    for view in views:
        for row in view.rows:
            for cell in row.cells:
                assert cell.source.checksum == document.checksum
                assert pointer_value(saved, cell.source.path) == cell.raw_value
                if cell.raw_value is None:
                    assert cell.display_text == "Unavailable"


@pytest.mark.parametrize("threshold", (0.25, None))
def test_first_summary_shows_failed_or_unknown_reserve_without_changing_capacity(
    reference_bytes: bytes,
    threshold: float | None,
) -> None:
    document = _project(reference_bytes)
    document["scenarios"][0]["analysis_settings"]["reserve_threshold"] = threshold
    run = _run(document)
    before = run.model_dump_json()
    views = run_views(run)
    _mapped(run, views)
    first = views[0]
    assert first.view_id == "summary-requirements"
    expected = False if threshold is not None else None
    assert (
        row_cell(first, first.rows[0], "overall_requirements_met").raw_value is expected
    )
    assert row_cell(first, first.rows[0], "thermal_limits_met").raw_value is True
    assert (
        row_cell(first, first.rows[0], "study_constraints_met/reserve").raw_value
        is expected
    )
    stages = next(view for view in views if view.view_id == "summary-stages")
    assert (
        row_cell(stages, stages.rows[0], "capacity_basis").raw_value
        == "total_heat_lift"
    )
    assert row_cell(stages, stages.rows[0], "reserve_threshold").raw_value == threshold
    cost = next(view for view in views if view.view_id == "summary-cost")
    assert row_cell(cost, cost.rows[0], "capital_total").display_text == "100 USD"
    assert row_cell(cost, cost.rows[0], "ownership_total").display_text == "Unavailable"
    report = compose_report(run, policy=ReportPolicy(include_figures=False))
    assert report.sections[0].tables[: len(views[:4])] == views[:4]
    assert report.sections[0].tables[-1].view_id.endswith("identity")
    assert before == run.model_dump_json()


def test_diff_summary_retains_independent_capital_and_requirements(
    reference_bytes: bytes,
) -> None:
    document = _project(reference_bytes)
    candidate = deepcopy(document["scenarios"][0])
    candidate["scenario_id"] = "candidate"
    candidate["system"]["heat_sources"][0]["power"]["value"] = 0.0026
    candidate["study"]["cost"]["line_items"][0]["amount"] = 50
    document["scenarios"].append(candidate)
    result = compare_project_execution_bytes(
        json.dumps(document).encode(), baseline_scenario_id="baseline"
    )
    assert isinstance(result, DiffExecution)
    views = diff_views(result.diff)
    _mapped(result.diff, views)
    first = views[0]
    assert first.view_id == "summary-diff-requirements"
    assert (
        row_cell(first, first.rows[0], "result/overall_requirements_met").raw_value
        is False
    )
    assert (
        row_cell(first, first.rows[1], "result/overall_requirements_met").raw_value
        is True
    )
    capital = next(view for view in views if view.view_id == "summary-diff-capital")
    assert (
        row_cell(capital, capital.rows[1], "capital_status").raw_value == "comparable"
    )
    assert row_cell(capital, capital.rows[1], "capital_delta").display_text == "-50 USD"
    ownership = next(view for view in views if view.view_id == "summary-diff-ownership")
    assert row_cell(ownership, ownership.rows[1], "ownership_delta").raw_value is None
    report = compose_diff_report(
        result.diff, runs=result.runs, policy=ReportPolicy(include_figures=False)
    )
    assert report.sections[0].tables[0] == first


def test_missing_case_and_cost_are_visible_without_fabricated_fields(
    reference_bytes: bytes,
) -> None:
    document = _project(reference_bytes)
    candidate = deepcopy(document["scenarios"][0])
    candidate["scenario_id"] = "candidate"
    candidate.pop("operating_case")
    candidate.pop("study")
    document["scenarios"].append(candidate)
    result = compare_project_execution_bytes(
        json.dumps(document).encode(), baseline_scenario_id="baseline"
    )
    assert isinstance(result, DiffExecution)
    views = diff_views(result.diff)
    _mapped(result.diff, views)
    first = views[0]
    assert (
        row_cell(first, first.rows[1], "result/overall_requirements_met").display_text
        == "Unavailable"
    )
    assert row_cell(first, first.rows[1], "status").raw_value == "missing_case"


def test_pdf_first_page_exposes_the_failed_requirement(reference_bytes: bytes) -> None:
    pypdf = pytest.importorskip("pypdf")
    from cryoopt.reporting.pdf_backend import render_report_pdf

    run = _run(_project(reference_bytes))
    report = compose_report(run, policy=ReportPolicy(include_figures=False))
    reader = pypdf.PdfReader(BytesIO(render_report_pdf(report, {})))
    first = reader.pages[0].extract_text()
    assert "Results summary" in first
    assert "All requirements met" in first
    assert "reserve met" in first
    assert "No" in first
    assert "Known cost totals" in "\n".join(
        page.extract_text() for page in reader.pages[:2]
    )
