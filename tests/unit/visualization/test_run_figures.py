from datetime import UTC, datetime
from warnings import catch_warnings, simplefilter

import pytest

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.application.run_context import RunContext
from cryoopt.contracts.balances import StageBalance, SystemBalance
from cryoopt.contracts.run import AnalysisRun, RunEnvironment, RunStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    FeasibilityStatus,
)
from cryoopt.visualization import render_run_figures, run_figure_specs


def _run(data: bytes) -> AnalysisRun:
    outcome = analyze_project_bytes(
        data,
        context=RunContext(
            run_id="run-figures",
            created_at_utc=datetime(2026, 8, 4, 12, tzinfo=UTC),
            environment=RunEnvironment(
                python_version="3.12.0",
                platform="test",
                dependencies=("pint==0.24", "pydantic==2.10", "scipy==1.15"),
            ),
            build_id="figure-tests",
        ),
    )
    assert isinstance(outcome, AnalysisRun)
    return outcome


def test_specs_reconcile_exactly_to_frozen_run_fields(
    reference_bytes: bytes,
) -> None:
    run = _run(reference_bytes)

    heat, margins, contributions = run_figure_specs(run)

    assert tuple(item.figure_id for item in (heat, margins, contributions)) == (
        "heat_budget",
        "stage_margins",
        "contributions",
    )
    expected_context = (
        run.input.scenario_id,
        run.status.calculation_status.value,
        run.status.applicability_status.value,
        run.status.evidence_status.value,
        run.status.feasibility_status.value,
    )
    for spec in (heat, margins, contributions):
        assert (
            spec.context.scenario_id,
            spec.context.calculation_status,
            spec.context.applicability_status,
            spec.context.evidence_status,
            spec.context.feasibility_status,
        ) == expected_context
        assert spec.context.project_id == run.input.project_id
        assert spec.context.run_id == run.run_id
        assert spec.context.source_checksum == run.input.source_checksum
        assert spec.context.project_fingerprint == run.input.project_fingerprint
        assert spec.context.scenario_fingerprint == run.input.input_fingerprint
        assert spec.context.result_fingerprint == run.result_fingerprint
        assert spec.context.checksum == run.checksum
        assert spec.context.package_version == run.engine.package_version
        assert spec.context.model_versions == tuple(
            f"{item.model_id}@{item.model_version}" for item in run.evidence_snapshot
        )
        assert spec.context.catalog_records == tuple(
            (
                f"{item.catalog_id}@{item.catalog_version}/"
                f"{item.record_id}@{item.record_version}:"
                f"{item.manifest_hash}:{item.record_hash}"
            )
            for item in run.catalog_snapshot
        )
        assert spec.context.diagnostic_codes == tuple(
            item.code for item in run.diagnostics
        )
        assert spec.y_label.endswith("(W)")

    assert heat.x_label == "Temperature stage"
    assert heat.y_label == "Heat flow (W)"
    assert margins.x_label == "Temperature stage"
    assert margins.y_label == "Power / margin (W)"
    assert contributions.x_label == "Contribution"
    assert contributions.y_label == "Heat-current magnitude (W)"

    assert tuple(item.category_id for item in heat.categories) == tuple(
        item.stage_id for item in run.stage_balances
    )
    assert tuple(item.values for item in heat.series) == (
        tuple(item.gross_heat_in_w for item in run.stage_balances),
        tuple(item.gross_heat_out_w for item in run.stage_balances),
        tuple(item.cooling_required_w for item in run.stage_balances),
    )
    assert tuple(item.values for item in margins.series) == (
        tuple(item.capacity_required_w for item in run.stage_balances),
        tuple(item.capacity_w for item in run.stage_balances),
        tuple(item.margin_w for item in run.stage_balances),
    )
    assert tuple(item.category_id for item in contributions.categories) == tuple(
        item.contribution_id for item in run.contributions
    )
    assert contributions.series[0].values == tuple(
        item.heat_current_w for item in run.contributions
    )
    for spec in (heat, margins):
        assert len({item.hatch for item in spec.series}) == len(spec.series)
        assert all(item.hatch and item.unit == "W" for item in spec.series)


def test_matplotlib_output_is_sorted_typed_and_deterministic(
    reference_bytes: bytes,
) -> None:
    run = _run(reference_bytes)

    first = render_run_figures(run, ("svg", "png"))
    second = render_run_figures(run, ("svg", "png"))

    assert first == second
    assert tuple(item.name for item in first) == tuple(
        sorted(item.name for item in first)
    )
    assert len(first) == 6
    metadata_values = (
        run.input.source_checksum,
        run.input.project_fingerprint,
        run.input.input_fingerprint,
        run.result_fingerprint,
        run.checksum,
        run.engine.package_version,
    )
    for item in first:
        assert all(value.encode() in item.data for value in metadata_values)
        if item.name.endswith(".png"):
            assert item.media_type == "image/png"
            assert item.data.startswith(b"\x89PNG\r\n\x1a\n")
            assert run.input.project_id.encode() in item.data
            assert run.result_fingerprint.encode() in item.data
        else:
            assert item.media_type == "image/svg+xml"
            assert b"<svg" in item.data[:1000]
            assert b'<clipPath id="cryoopt-clip-0">' in item.data
            assert b"1970-01-01T00:00:00Z" in item.data
            assert run.input.project_id.encode() in item.data
            assert run.result_fingerprint.encode() in item.data


def test_renderer_rejects_duplicate_formats_and_allows_none(
    reference_bytes: bytes,
) -> None:
    run = _run(reference_bytes)

    assert render_run_figures(run, ()) == ()
    with pytest.raises(ValueError, match="formats must be unique"):
        render_run_figures(run, ("png", "png"))


def test_incomplete_and_null_fields_remain_explicit(
    reference_bytes: bytes,
) -> None:
    incomplete = _incomplete_run(_run(reference_bytes))

    heat, margins, contributions = run_figure_specs(incomplete)

    assert heat.context.calculation_status == "incomplete"
    assert heat.context.applicability_status == "out_of_domain"
    assert heat.series[0].values[0] is not None
    assert heat.series[1].values == (None,)
    assert heat.series[2].values == (None,)
    assert all(value is None for series in margins.series for value in series.values)
    assert contributions.categories == ()
    rendered = render_run_figures(incomplete, ("svg",))
    text = b"\n".join(item.data for item in rendered)
    assert b"N/A" in text
    assert margins.empty_message.encode() in text
    assert contributions.empty_message.encode() in text
    assert b"calculation: incomplete" in text
    assert b"applicability: out_of_domain" in text


def test_contribution_figure_has_a_deterministic_supported_size(
    reference_bytes: bytes,
) -> None:
    run = _run(reference_bytes)
    source = run.contributions[0]
    source_values = {
        field_name: getattr(source, field_name)
        for field_name in type(source).model_fields
        if field_name not in {"contribution_id", "heat_current_w"}
    }
    contributions = tuple(
        type(source).model_construct(
            **source_values,
            contribution_id=f"load-{index:03d}",
            heat_current_w=float(index + 1),
        )
        for index in range(40)
    )
    values = {
        field_name: getattr(run, field_name) for field_name in AnalysisRun.model_fields
    }
    values["contributions"] = contributions
    expanded = AnalysisRun.model_construct(**values)

    contribution_spec = run_figure_specs(expanded)[2]

    assert len(contribution_spec.categories) == 24
    assert contribution_spec.selection_note == (
        "Showing 24 of 40 contributions by magnitude"
    )
    assert contribution_spec.series[0].values == tuple(
        float(index) for index in range(17, 41)
    )

    with catch_warnings(record=True) as caught:
        simplefilter("always")
        figures = render_run_figures(expanded, ("svg",))

    contribution_svg = next(
        item.data for item in figures if item.name == "contributions.svg"
    )
    assert caught == []
    assert contribution_spec.selection_note.encode() in contribution_svg
    assert contribution_spec.x_label.encode() in contribution_svg
    assert contribution_spec.y_label.encode() in contribution_svg
    assert b"load-016" in contribution_svg
    assert b"load-039" in contribution_svg
    assert b"load-015" not in contribution_svg
    assert b"<pattern" in contribution_svg


def _incomplete_run(run: AnalysisRun) -> AnalysisRun:
    stage = run.stage_balances[0]
    stage_values = {
        field_name: getattr(stage, field_name)
        for field_name in StageBalance.model_fields
    }
    stage_values.update(
        gross_heat_out_w=None,
        cooling_required_w=None,
        capacity_required_w=None,
        capacity_w=None,
        margin_w=None,
        calculation_status=CalculationStatus.INCOMPLETE,
        applicability_status=ApplicabilityStatus.OUT_OF_DOMAIN,
        feasibility_status=FeasibilityStatus.UNAVAILABLE,
        diagnostic_codes=("TEST_VALUE_UNAVAILABLE",),
    )
    incomplete_stage = StageBalance.model_construct(**stage_values)
    system_values = {
        field_name: getattr(run.system_balance, field_name)
        for field_name in SystemBalance.model_fields
    }
    system_values.update(
        calculation_status=CalculationStatus.INCOMPLETE,
        applicability_status=ApplicabilityStatus.OUT_OF_DOMAIN,
        feasibility_status=FeasibilityStatus.UNAVAILABLE,
    )
    status = RunStatus(
        calculation_status=CalculationStatus.INCOMPLETE,
        applicability_status=ApplicabilityStatus.OUT_OF_DOMAIN,
        evidence_status=run.status.evidence_status,
        feasibility_status=FeasibilityStatus.UNAVAILABLE,
    )
    run_values = {
        field_name: getattr(run, field_name) for field_name in AnalysisRun.model_fields
    }
    run_values.update(
        contributions=(),
        stage_balances=(incomplete_stage,),
        system_balance=SystemBalance.model_construct(**system_values),
        status=status,
    )
    return AnalysisRun.model_construct(**run_values)
