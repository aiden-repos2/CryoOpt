import json
from datetime import UTC, datetime

from tests.unit._typed_fixture import variant_document
from tests.unit.diff_support import basis, scenario

from cryoopt.analysis.diff_adapters import (
    comparable_from_analysis_run,
    comparable_from_thermal_budget,
)
from cryoopt.analysis.diff_models import CatalogManifestBasis
from cryoopt.analysis.results import (
    BalanceEvaluation,
    ComponentEvaluation,
    ThermalBudgetEvaluation,
)
from cryoopt.analysis.thermal_budget import evaluate_thermal_budget
from cryoopt.contracts.cable_results import CableAssemblyResult
from cryoopt.contracts.project import (
    ModelPolicy,
    NumericalPolicyReference,
    SystemProject,
)
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.run import (
    AnalysisRun,
    EngineIdentity,
    RunEnvironment,
    RunInput,
    RunNumericalPolicy,
    RunStatus,
)
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    FeasibilityStatus,
)
from cryoopt.normalization.inputs import normalize_project_inputs


def test_thermal_budget_adapter_requires_explicit_context() -> None:
    source = scenario("source")
    components = ComponentEvaluation((), (), (), ())
    balances = BalanceEvaluation(
        source.stage_balances,
        source.system_balance,
        (),
    )
    result = ThermalBudgetEvaluation(components, balances, ())

    comparable = comparable_from_thermal_budget(
        scenario_id="scenario-a",
        basis=basis(),
        result=result,
        source_result_fingerprint=f"sha256:{'7' * 64}",
    )

    assert comparable.scenario_id == "scenario-a"
    assert comparable.stage_balances is not result.balances.stage_balances
    assert comparable.stage_balances == result.balances.stage_balances
    assert comparable.source_result_fingerprint == f"sha256:{'7' * 64}"


def test_thermal_budget_adapter_projects_cable_results(
    reference_bytes: bytes,
) -> None:
    project = SystemProject.model_validate_json(
        json.dumps(variant_document(reference_bytes))
    )
    inputs = normalize_project_inputs(project).scenarios[0]

    comparable = comparable_from_thermal_budget(
        scenario_id=inputs.scenario_id,
        basis=basis(),
        result=evaluate_thermal_budget(inputs),
    )

    assert len(comparable.cable_results) == 1
    assert comparable.cable_results[0].cable_id == "cable-1"
    assert comparable.cable_results[0].trade is not None


def test_diff_basis_canonicalizes_mapping_like_fields() -> None:
    diff_basis = basis(
        model_versions=(
            ("SM-CAP-001", "1.0.0"),
            ("SM-BAL-001", "1.0.0"),
        ),
        catalog_manifests=(
            CatalogManifestBasis("materials", "1.0.0", f"sha256:{'8' * 64}"),
            CatalogManifestBasis("cables", "1.0.0", f"sha256:{'9' * 64}"),
        ),
    )

    assert diff_basis.model_versions[0][0] == "SM-BAL-001"
    assert diff_basis.catalog_manifests[0].catalog_id == "cables"


def test_analysis_run_adapter_matches_the_explicit_in_memory_adapter(
    reference_bytes: bytes,
) -> None:
    source = scenario("scenario-a")
    project = _source_project()
    calculation = SystemProject.model_validate_json(reference_bytes).scenarios[0]
    run_input = RunInput.model_construct(
        project_id="project-1",
        scenario_id="scenario-a",
        source_artifact_hash=f"sha256:{'1' * 64}",
        source_project_snapshot=project,
        calculation_scenario_snapshot=calculation,
        project_fingerprint=f"sha256:{'2' * 64}",
        project_fingerprint_policy="sha256-f64-project-v1",
        input_fingerprint=f"sha256:{'2' * 64}",
        fingerprint_policy="sha256-f64-scenario-v1",
        normalized_project_snapshot={},
        normalized_snapshot={},
    )
    run = AnalysisRun.model_construct(
        run_schema_version=1,
        run_id="run-1",
        created_at_utc=datetime.now(UTC),
        engine=EngineIdentity(package_version="0.1.0", build_id="build-1"),
        input=run_input,
        catalog_snapshot=(),
        evidence_snapshot=(),
        numerical_policy=RunNumericalPolicy(
            policy_id="NUM-001",
            policy_version=1,
            physical_constants_version="1.0.0",
        ),
        contributions=(),
        cable_results=(),
        stage_balances=source.stage_balances,
        system_balance=source.system_balance,
        diagnostics=(),
        status=RunStatus(
            calculation_status=CalculationStatus.COMPLETE,
            applicability_status=ApplicabilityStatus.APPLICABLE,
            evidence_status=EvidenceStatus.UNREVIEWED,
            feasibility_status=FeasibilityStatus.FEASIBLE,
        ),
        result_fingerprint=f"sha256:{'7' * 64}",
        result_fingerprint_policy="sha256-f64-result-v1",
        environment=RunEnvironment(python_version="3.12", platform="test"),
        artifact_hash_policy="sha256-json-artifact-v1",
        artifact_hash=f"sha256:{'8' * 64}",
    )
    from_run = comparable_from_analysis_run(run)
    budget = ThermalBudgetEvaluation(
        ComponentEvaluation((), (), (), ()),
        BalanceEvaluation(source.stage_balances, source.system_balance, ()),
        (),
    )
    explicit = comparable_from_thermal_budget(
        scenario_id="scenario-a",
        basis=from_run.basis,
        result=budget,
        source_result_fingerprint=f"sha256:{'7' * 64}",
    )

    assert from_run == explicit

    cable = CableAssemblyResult(
        cable_id="cable-a",
        model_version="1.0.0",
        contribution_ids=("cable-a-segment-001",),
        calculation_status=CalculationStatus.INCOMPLETE,
        applicability_status=ApplicabilityStatus.OUT_OF_DOMAIN,
        evidence_status=EvidenceStatus.UNREVIEWED,
        trade=None,
        diagnostic_codes=("CBL_COUNT_INVALID",),
    )
    values = {
        field_name: getattr(run, field_name) for field_name in AnalysisRun.model_fields
    }
    values["cable_results"] = (cable,)
    run_with_cable = AnalysisRun.model_construct(**values)
    assert comparable_from_analysis_run(run_with_cable).cable_results == (cable,)


def _source_project() -> SystemProject:
    policy = ModelPolicy(
        numerical_policy=NumericalPolicyReference(policy_id="NUM-001", version=1),
        physical_constants_version="1.0.0",
        model_versions={"SM-BAL-001": "1.0.0"},
    )
    return SystemProject.model_construct(
        schema_version=1,
        project_id="project-1",
        metadata=None,
        catalog_manifests=(),
        scenarios=(),
        model_policy=policy,
        migration_history=(),
        display_preferences={},
        extensions={},
    )
