from dataclasses import replace

from hypothesis import given, seed, settings
from hypothesis import strategies as st

from cryoopt.analysis.balances import evaluate_balances
from cryoopt.analysis.edge_conservation import reconcile_passive_edges
from cryoopt.analysis.results import ComponentEvaluation, StageCapacityEvaluation
from cryoopt.contracts.contributions import (
    AuthoredSourceReference,
    Contribution,
    LedgerEntry,
    ResolvedDataReference,
)
from cryoopt.contracts.heat_sources import OriginKind
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    ContributionStatus,
    RequirementClass,
)
from cryoopt.domain.curves import ConstantCapacity, TemperatureRange
from cryoopt.domain.records import CapacityBasis, CapacityRecord, CapacitySelection
from cryoopt.domain.system import (
    AnalysisSettings,
    ModelPolicyInputs,
    NodeRole,
    ScenarioInputs,
    SystemInputs,
    ThermalNode,
)

PROPERTY_SETTINGS = settings(max_examples=24, deadline=None, database=None)
_HASH = f"sha256:{'1' * 64}"
_SOURCE = AuthoredSourceReference(
    origin_kind=OriginKind.ENGINEERING_ASSUMPTION,
    source_note="Synthetic balance property test.",
)


def _selection(stage_id: str, capacity_w: float = 10.0) -> CapacitySelection:
    configuration_id = f"configuration-{stage_id}"
    return CapacitySelection(
        model_id="SM-CAP-001",
        model_version="1.0.0",
        operating_configuration_id=configuration_id,
        record=CapacityRecord(
            record_id=f"capacity-{stage_id}",
            record_version="1.0.0",
            source_conditions=("property test",),
            capacity_basis=CapacityBasis.TOTAL_HEAT_LIFT,
            baseline_configuration_id=configuration_id,
            held_constant_conditions=("property test",),
            curve=ConstantCapacity(
                capacity_w, TemperatureRange(minimum_k=1.0, maximum_k=10.0)
            ),
            content_hash=_HASH,
        ),
        contribution_accounting=(),
    )


def _scenario(stage_ids: tuple[str, ...]) -> ScenarioInputs:
    return ScenarioInputs(
        scenario_id="property-scenario",
        system=SystemInputs(
            nodes=(
                ThermalNode(
                    "ambient", NodeRole.BOUNDARY_RESERVOIR, 300.0, None
                ),
                *(
                    ThermalNode(
                        stage_id,
                        NodeRole.REFRIGERATED_STAGE,
                        4.0,
                        _selection(stage_id),
                    )
                    for stage_id in stage_ids
                ),
            ),
            thermal_paths=(),
            cable_assemblies=(),
            heat_sources=(),
        ),
        analysis_settings=AnalysisSettings(None, ()),
        model_policy=ModelPolicyInputs("NUM-001", 1, "1.0.0", ()),
    )


def _capacity(stage_id: str) -> StageCapacityEvaluation:
    configuration_id = f"configuration-{stage_id}"
    return StageCapacityEvaluation(
        stage_id=stage_id,
        model_id="SM-CAP-001",
        model_version="1.0.0",
        operating_configuration_id=configuration_id,
        capacity_basis=CapacityBasis.TOTAL_HEAT_LIFT,
        baseline_configuration_id=configuration_id,
        capacity_w=10.0,
        calculation_status=CalculationStatus.COMPLETE,
        applicability_status=ApplicabilityStatus.APPLICABLE,
        evidence_status=EvidenceStatus.VERIFIED,
        data_reference=ResolvedDataReference(
            record_id=f"capacity-{stage_id}",
            record_version="1.0.0",
            content_hash=_HASH,
        ),
    )


def _components(
    stage_ids: tuple[str, ...], contributions: tuple[Contribution, ...]
) -> ComponentEvaluation:
    return ComponentEvaluation(
        contributions=contributions,
        capacities=tuple(_capacity(stage_id) for stage_id in stage_ids),
        cables=(),
        diagnostics=(),
    )


def _load(contribution_id: str, stage_id: str, heat_w: float) -> Contribution:
    return Contribution(
        contribution_id=contribution_id,
        owner_id=f"owner-{contribution_id}",
        requirement=RequirementClass.REQUIRED,
        status=ContributionStatus.VALID,
        model_id="SM-FIX-001",
        model_version="1.0.0",
        authored_source=_SOURCE,
        receiving_stage_id=stage_id,
        heat_current_w=heat_w,
        ledger_entries=(LedgerEntry(node_id=stage_id, signed_heat_w=heat_w),),
        applicability_status=ApplicabilityStatus.APPLICABLE,
        evidence_status=EvidenceStatus.VERIFIED,
    )


def _passive(
    contribution_id: str,
    hot_id: str,
    cold_id: str,
    heat_w: float,
) -> Contribution:
    return Contribution(
        contribution_id=contribution_id,
        owner_id=f"owner-{contribution_id}",
        requirement=RequirementClass.REQUIRED,
        status=ContributionStatus.VALID,
        model_id="SM-CND-001",
        model_version="1.0.0",
        authored_source=_SOURCE,
        endpoint_node_ids=(hot_id, cold_id),
        heat_current_w=heat_w,
        ledger_entries=(
            LedgerEntry(node_id=hot_id, signed_heat_w=-heat_w),
            LedgerEntry(node_id=cold_id, signed_heat_w=heat_w),
        ),
        applicability_status=ApplicabilityStatus.APPLICABLE,
        evidence_status=EvidenceStatus.VERIFIED,
    )


def _unavailable_optional() -> Contribution:
    return Contribution(
        contribution_id="optional-edge",
        owner_id="owner-optional-edge",
        requirement=RequirementClass.OPTIONAL,
        status=ContributionStatus.UNAVAILABLE_OPTIONAL,
        model_id="SM-CND-001",
        model_version="1.0.0",
        authored_source=_SOURCE,
        endpoint_node_ids=("ambient", "stage-a"),
        applicability_status=ApplicabilityStatus.OUT_OF_DOMAIN,
        evidence_status=EvidenceStatus.NOT_ASSESSED,
        diagnostic_codes=("OPTIONAL_EDGE_UNAVAILABLE",),
    )


@seed(2026080206)
@PROPERTY_SETTINGS
@given(order=st.permutations((0, 1, 2)))
def test_contribution_order_cannot_change_balances_or_diagnostics(
    order: tuple[int, ...],
) -> None:
    stage_ids = ("stage-a", "stage-b")
    contributions = (
        _load("local-a", "stage-a", 1.0),
        _passive("outbound-a", "stage-a", "ambient", 2.0),
        _load("local-b", "stage-b", 3.0),
    )
    components = _components(stage_ids, contributions)
    expected = evaluate_balances(_scenario(stage_ids), components)
    permuted = replace(
        components,
        contributions=tuple(contributions[index] for index in order),
    )

    actual = evaluate_balances(_scenario(stage_ids), permuted)

    assert actual == expected
    assert tuple(item.code for item in actual.diagnostics) == (
        "HEATING_REQUIRED_FOR_SETPOINT",
    )


@seed(2026080207)
@PROPERTY_SETTINGS
@given(stage_order=st.permutations(("stage-c", "stage-a", "stage-b")))
def test_equal_reserve_ties_always_rank_lexically(
    stage_order: tuple[str, ...],
) -> None:
    contributions = tuple(
        _load(f"load-{stage_id}", stage_id, 4.0) for stage_id in stage_order
    )

    result = evaluate_balances(
        _scenario(stage_order), _components(stage_order, contributions)
    )

    assert tuple(stage.stage_id for stage in result.stage_balances) == (
        "stage-a",
        "stage-b",
        "stage-c",
    )
    assert tuple(stage.bottleneck_rank for stage in result.stage_balances) == (
        1,
        2,
        3,
    )
    assert result.system_balance.primary_bottleneck_stage_id == "stage-a"


@seed(2026080208)
@PROPERTY_SETTINGS
@given(
    currents=st.lists(
        st.floats(
            min_value=0.0,
            max_value=1.0e200,
            allow_nan=False,
            allow_infinity=False,
            allow_subnormal=False,
        ),
        min_size=1,
        max_size=16,
    )
)
def test_complete_passive_ledgers_conserve_for_finite_currents(
    currents: list[float],
) -> None:
    contributions = tuple(
        _passive(f"edge-{index:02d}", "ambient", "stage-a", current)
        for index, current in enumerate(currents)
    )

    result = reconcile_passive_edges(contributions)

    assert result.residual_w == 0.0
    assert result.tolerance_w == 1.0e-12 * max(currents)
    assert result.complete
    assert result.diagnostic_codes == ()
    assert result.diagnostics == ()


@seed(2026080209)
@PROPERTY_SETTINGS
@given(
    load_w=st.floats(
        min_value=1.0e-9,
        max_value=9.0,
        allow_nan=False,
        allow_infinity=False,
        allow_subnormal=False,
    )
)
def test_unavailable_optional_term_cannot_change_scientific_result(
    load_w: float,
) -> None:
    stage_ids = ("stage-a",)
    required = _load("required-load", "stage-a", load_w)
    scenario = _scenario(stage_ids)
    base = evaluate_balances(
        scenario, _components(stage_ids, (required,))
    )
    extended = evaluate_balances(
        scenario,
        _components(stage_ids, (required, _unavailable_optional())),
    )

    assert base.stage_balances[0].model_dump(
        exclude={"contribution_ids"}
    ) == extended.stage_balances[0].model_dump(exclude={"contribution_ids"})
    assert extended.stage_balances[0].contribution_ids == (
        "optional-edge",
        "required-load",
    )
    assert extended.system_balance == base.system_balance
    assert extended.diagnostics == base.diagnostics
