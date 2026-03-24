from typing import cast

import pytest
from tests.unit.diff_support import basis, scenario, screening_scenario

from cryoopt.analysis.diff_models import (
    CatalogManifestBasis,
    DeltaStatus,
    DiffStatus,
    EngineBasis,
    MetricId,
    ScenarioOutcome,
    SourceValueStatus,
    UnavailableScenario,
)
from cryoopt.analysis.scenario_diff import compare_named_scenarios


@pytest.mark.parametrize(
    ("outcomes", "baseline_id", "code"),
    (
        (
            (scenario("baseline"),),
            "baseline",
            "COMPARISON_REQUIRES_MULTIPLE_SCENARIOS",
        ),
        (
            (scenario("same"), scenario("same")),
            "same",
            "COMPARISON_SCENARIO_DUPLICATE",
        ),
        (
            (scenario("first"), scenario("second")),
            "absent",
            "COMPARISON_BASELINE_MISSING",
        ),
    ),
)
def test_structural_request_errors_fail_before_rows(
    outcomes: tuple[ScenarioOutcome, ...], baseline_id: str, code: str
) -> None:
    result = compare_named_scenarios(
        outcomes,
        baseline_scenario_id=baseline_id,
    )

    assert result.status is DiffStatus.FAILED
    assert result.metrics == ()
    assert code in {item.code for item in result.diagnostics}


@pytest.mark.parametrize(
    ("field", "replacement"),
    (
        ("project_id", "project-2"),
        ("source_checksum", f"sha256:{'4' * 64}"),
        ("project_fingerprint", f"sha256:{'5' * 64}"),
        ("fingerprint_policy", "cryoopt-input-v2"),
        ("engine", EngineBasis("0.2.0", "build-1")),
        ("model_versions", (("SM-BAL-001", "2.0.0"),)),
        (
            "catalog_manifests",
            (CatalogManifestBasis("cables", "1.0.0", f"sha256:{'6' * 64}"),),
        ),
        ("numerical_policy_id", "NUM-002"),
        ("numerical_policy_version", 2),
        ("physical_constants_version", "2.0.0"),
    ),
)
def test_every_common_basis_field_requires_exact_equality(
    field: str, replacement: object
) -> None:
    candidate_basis = basis(**{field: replacement})
    result = compare_named_scenarios(
        (
            scenario("baseline"),
            scenario("candidate", diff_basis=candidate_basis),
        ),
        baseline_scenario_id="baseline",
    )

    assert result.status is DiffStatus.FAILED
    assert result.metrics == ()
    issue = next(
        item
        for item in result.diagnostics
        if item.code == "COMPARISON_INCOMPATIBLE_RUN"
    )
    differing = cast(tuple[str, ...], issue.context["differing_fields"])
    assert differing == (field,)


def test_screening_source_values_remain_visible_but_have_no_deltas() -> None:
    result = compare_named_scenarios(
        (scenario("baseline"), screening_scenario("screening")),
        baseline_scenario_id="baseline",
    )

    row = next(item for item in result.metrics if item.metric_id is MetricId.MARGIN)
    screening = row.cells[1]
    assert result.status is DiffStatus.INCOMPLETE
    assert screening.source_value == 6.0
    assert screening.source_status is SourceValueStatus.AVAILABLE
    assert screening.absolute_delta is None
    assert screening.absolute_status is DeltaStatus.OUTCOME_INELIGIBLE
    assert screening.diagnostic_codes == ("COMPARISON_OUTCOME_INELIGIBLE",)


def test_unavailable_outcome_is_retained_with_explicit_cells() -> None:
    unavailable = UnavailableScenario("unavailable", basis())
    result = compare_named_scenarios(
        (unavailable, scenario("baseline")),
        baseline_scenario_id="baseline",
    )

    assert tuple(item.scenario_id for item in result.outcomes) == (
        "baseline",
        "unavailable",
    )
    assert len(result.metrics) == 7
    cell = result.metrics[0].cells[1]
    assert cell.source_status is SourceValueStatus.OUTCOME_UNAVAILABLE
    assert cell.source_value is None
    assert cell.absolute_status is DeltaStatus.OUTCOME_INELIGIBLE
    assert result.status is DiffStatus.INCOMPLETE


def test_ineligible_baseline_is_incomplete_instead_of_failed() -> None:
    result = compare_named_scenarios(
        (screening_scenario("baseline"), scenario("candidate")),
        baseline_scenario_id="baseline",
    )

    candidate = next(
        item for item in result.metrics if item.metric_id is MetricId.MARGIN
    ).cells[1]
    assert result.status is DiffStatus.INCOMPLETE
    assert result.metrics
    assert candidate.source_value == 6.0
    assert candidate.absolute_status is DeltaStatus.BASELINE_INELIGIBLE


def test_unavailable_candidate_does_not_suppress_other_valid_deltas() -> None:
    result = compare_named_scenarios(
        (
            scenario("baseline", load_w=4.0),
            scenario("candidate", load_w=6.0),
            UnavailableScenario("unavailable", basis()),
        ),
        baseline_scenario_id="baseline",
    )

    row = next(
        item for item in result.metrics if item.metric_id is MetricId.SIGNED_BALANCE
    )
    assert result.status is DiffStatus.INCOMPLETE
    assert row.cells[1].absolute_delta == 2.0
    assert row.cells[1].relative_delta == 0.5
    assert row.cells[2].absolute_delta is None


def test_diagnostics_use_canonical_path_code_object_order() -> None:
    result = compare_named_scenarios(
        (scenario("candidate", load_w=2.0), scenario("baseline", load_w=0.0)),
        baseline_scenario_id="baseline",
    )

    keys = tuple(
        (item.path, item.code, item.object_id or "") for item in result.diagnostics
    )
    assert keys == tuple(sorted(keys))
