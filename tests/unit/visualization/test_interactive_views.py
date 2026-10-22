import json
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest

from cryoopt import AnalysisRun, analyze_project_bytes, analyze_project_file
from cryoopt.json_types import JsonValue
from cryoopt.visualization.run_views import run_views
from cryoopt.visualization.view_cells import (
    pointer_value,
    source_cell,
    view_source,
)
from cryoopt.visualization.view_plot_data import numeric_value, row_cell
from cryoopt.visualization.view_types import ViewSpec

ROOT = Path(__file__).resolve().parents[3]


def _assert_mapping(run: AnalysisRun, views: tuple[ViewSpec, ...]) -> None:
    source = view_source(run)
    for view in views:
        assert view.source_checksum == run.checksum
        assert view.source_result_fingerprint == run.result_fingerprint
        for tag in view.statuses:
            assert tag.source.checksum == run.checksum
            assert pointer_value(source.payload, tag.source.path) == tag.value
        for row in view.rows:
            for cell in row.cells:
                assert cell.source.checksum == run.checksum
                assert pointer_value(source.payload, cell.source.path) == cell.raw_value
                if cell.unit == cell.display_unit:
                    assert cell.display_value == cell.raw_value
                if cell.raw_value is None:
                    assert cell.display_value is None
                    assert cell.display_text == "Unavailable"
                for tag in cell.statuses:
                    assert pointer_value(source.payload, tag.source.path) == tag.value


@pytest.mark.parametrize(
    ("fixture", "scenario"),
    (
        ("first_slice", None),
        ("golden/gld_002", "ideal-intercepts"),
        ("golden/gld_005", "overloaded"),
        ("golden/gld_009", "configuration-mismatch"),
        ("golden/gld_010", "incremental-a-reference"),
    ),
)
def test_every_interactive_cell_and_status_has_an_exact_source(
    fixture: str,
    scenario: str | None,
) -> None:
    run = analyze_project_file(
        ROOT / "examples" / fixture / "project.json", scenario_id=scenario
    )
    assert isinstance(run, AnalysisRun)
    saved = run.model_dump_json()

    views = run_views(run)

    _assert_mapping(run, views)
    assert views == run_views(run)
    assert saved == run.model_dump_json()
    assert {view.kind for view in views} == {
        "heat_flow",
        "stage_budget",
        "cooling_curve",
        "cable_contributions",
        "cable_trade",
        "table",
    }
    field = "title"
    with pytest.raises(FrozenInstanceError):
        setattr(views[0], field, "changed")


def test_zero_capacity_and_missing_capacity_are_not_interchangeable(
    reference_bytes: bytes,
) -> None:
    document = json.loads(reference_bytes)
    nodes = document["scenarios"][0]["system"]["nodes"]
    nodes[1]["capacity"]["record"]["capacity_model"]["capacity"]["value"] = 0.0
    nodes.append(
        {
            "node_id": "no-capacity",
            "name": "No capacity",
            "role": "refrigerated_stage",
            "temperature": {"value": 50.0, "unit": "K"},
        }
    )
    run = analyze_project_bytes(json.dumps(document).encode())
    assert isinstance(run, AnalysisRun)
    views = run_views(run)
    _assert_mapping(run, views)
    budget = next(view for view in views if view.kind == "stage_budget")
    capacities = {
        row.row_id: row_cell(budget, row, "capacity_w") for row in budget.rows
    }

    assert capacities["stage-4k"].display_value == 0.0
    assert capacities["stage-4k"].display_text == "0 W"
    assert capacities["no-capacity"].display_value is None
    assert capacities["no-capacity"].display_text == "Unavailable"
    margin = numeric_value(row_cell(budget, budget.rows[1], "margin_w"))
    assert margin is not None and margin < 0.0


def test_cable_views_retain_each_signed_ledger_entry_and_optional_gaps() -> None:
    run = analyze_project_file(
        ROOT / "examples/golden/gld_002/project.json", scenario_id="ideal-intercepts"
    )
    assert isinstance(run, AnalysisRun)
    views = run_views(run)
    terms = next(view for view in views if view.kind == "cable_contributions")
    assert len(terms.rows) == sum(
        len(term.ledger_entries) for term in run.contributions
    )
    signs = [numeric_value(row_cell(terms, row, "signed_heat_w")) for row in terms.rows]
    assert any(value is not None and value < 0 for value in signs)
    assert any(value is not None and value > 0 for value in signs)
    trade = next(view for view in views if view.kind == "cable_trade")
    assert run.cable_results[0].trade is not None
    assert (
        row_cell(trade, trade.rows[0], "mass_kg").display_value
        == run.cable_results[0].trade.mass_kg
    )
    assert row_cell(trade, trade.rows[0], "attenuation_db").display_value is None


def test_cooling_knots_preserve_authored_values_and_only_convert_display_units(
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    document = json.loads(reference_bytes)
    record = document["scenarios"][0]["system"]["nodes"][1]["capacity"]["record"]
    record["capacity_model"] = {
        "model_kind": "pchip_table",
        "knots": [
            {
                "temperature": {"value": 3500.0, "unit": "mK"},
                "capacity": {"value": 4.0, "unit": "mW"},
            },
            {
                "temperature": {"value": 4500.0, "unit": "mK"},
                "capacity": {"value": 6.0, "unit": "mW"},
            },
        ],
    }
    run = analyze_project_bytes(json.dumps(document).encode())
    assert isinstance(run, AnalysisRun)

    def forbidden(*args: object, **kwargs: object) -> float:
        raise AssertionError("presentation must not evaluate a capacity curve")

    monkeypatch.setattr("cryoopt.physics.capacity.evaluate_capacity_w", forbidden)
    views = run_views(run)
    _assert_mapping(run, views)
    cooling = next(view for view in views if view.kind == "cooling_curve")
    first = cooling.rows[0]
    assert row_cell(cooling, first, "temperature").raw_value == 3500.0
    assert row_cell(cooling, first, "temperature").display_value == 3.5
    assert row_cell(cooling, first, "capacity").raw_value == 4.0
    assert row_cell(cooling, first, "capacity").display_value == 0.004
    assert (
        row_cell(cooling, first, "source_conditions_0").raw_value
        == record["source_conditions"][0]
    )
    assert (
        row_cell(cooling, first, "held_constant_conditions_0").raw_value
        == record["held_constant_conditions"][0]
    )
    assert len(cooling.rows) == 3
    assert (
        row_cell(cooling, cooling.rows[-1], "capacity").raw_value
        == run.stage_balances[0].capacity_w
    )


def test_view_cells_reject_non_scalar_sources_and_incompatible_units(
    reference_bytes: bytes,
) -> None:
    run = analyze_project_bytes(reference_bytes)
    assert isinstance(run, AnalysisRun)
    source = view_source(run)
    with pytest.raises(ValueError, match="scalar"):
        source_cell(source, "bad", "/status")
    with pytest.raises(ValueError, match="cannot convert"):
        source_cell(
            source,
            "bad-unit",
            "/stage_balances/0/capacity_w",
            unit="W",
            display_unit="kg",
        )
    with pytest.raises(ValueError, match="align"):
        replace(run_views(run)[0], columns=())


def test_source_pointer_escaping_and_canonical_array_indexes() -> None:
    payload: dict[str, JsonValue] = {"a/b": {"~key": [0.0, None]}}
    assert pointer_value(payload, "/a~1b/~0key/1") is None
    with pytest.raises(ValueError, match="canonical"):
        pointer_value(payload, "/a~1b/~0key/01")
    with pytest.raises(ValueError, match="RFC6901"):
        pointer_value(payload, "/a~2b")


def test_unavailable_flow_is_retained_beside_genuine_zero(
    reference_bytes: bytes,
) -> None:
    document = json.loads(reference_bytes)
    system = document["scenarios"][0]["system"]
    system["heat_sources"][0]["power"]["value"] = 0.0
    system["thermal_paths"][0]["area"]["value"] = 1e308
    run = analyze_project_bytes(json.dumps(document).encode())
    assert isinstance(run, AnalysisRun)
    views = run_views(run)
    _assert_mapping(run, views)
    flow = next(view for view in views if view.kind == "heat_flow")
    cells = {
        row.cells[1].raw_value: row_cell(flow, row, "heat_current_w")
        for row in flow.rows
    }
    assert cells["payload-fixed-1"].raw_value == 0.0
    assert cells["support-1"].raw_value is None
    assert cells["support-1"].diagnostic_codes


def test_incomplete_cable_retains_null_trade_and_segment_rows() -> None:
    document = json.loads((ROOT / "examples/golden/gld_002/project.json").read_bytes())
    cable = document["scenarios"][0]["system"]["cable_assemblies"][0]
    for constituent in cable["construction"]["constituents"]:
        constituent["cross_section"]["value"] = 1e308
    run = analyze_project_bytes(
        json.dumps(document).encode(), scenario_id="ideal-intercepts"
    )
    assert isinstance(run, AnalysisRun)
    assert run.cable_results[0].trade is None
    views = run_views(run)
    _assert_mapping(run, views)
    trade = next(view for view in views if view.kind == "cable_trade")
    assert row_cell(trade, trade.rows[0], "mass_kg").raw_value is None
    assert (
        row_cell(trade, trade.rows[0], "mass_kg").source.path
        == "/cable_results/0/trade"
    )
    terms = next(view for view in views if view.kind == "cable_contributions")
    assert len(terms.rows) == len(run.cable_results[0].contribution_ids)
    assert all(
        row_cell(terms, row, "signed_heat_w").raw_value is None for row in terms.rows
    )
