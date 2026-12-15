"""Finite optimization reuses verifiable forward runs and fixed cases."""

import json

import pytest
from tests.integration._optimization_support import (
    authored_document as _authored_document,
)
from tests.integration._optimization_support import (
    authored_problem as _authored_problem,
)
from tests.integration._optimization_support import (
    cable_document as _cable_document,
)
from tests.integration._optimization_support import (
    generated_problem as _generated_problem,
)
from tests.integration._optimization_support import (
    project as _project,
)
from tests.integration._optimization_support import (
    ref as _ref,
)

from cryoopt.application.optimization_candidates import (
    OptimizationInputError,
    materialize_candidates,
)
from cryoopt.application.optimization_evaluation import evaluate_optimization
from cryoopt.application.optimization_workflow import run_optimization
from cryoopt.application.run_context import default_run_context
from cryoopt.catalogs.registry import CatalogRegistry
from cryoopt.catalogs.snapshots import CatalogRecordEntry, CatalogSnapshot
from cryoopt.contracts.cables import InlineCableRecord
from cryoopt.contracts.catalog import (
    CatalogManifestReference,
    LicensingStatus,
    RecordReference,
    SourceKind,
)
from cryoopt.contracts.optimization_problem import (
    ConstructionOption,
    CountOption,
    MetricTarget,
    OptimizationConstraint,
)
from cryoopt.contracts.provenance import EvidenceStatus, ReviewDecision
from cryoopt.io.run_json import analysis_run_json, load_analysis_run


def test_generated_choices_are_sorted_and_analyzed_with_fixed_workload() -> None:
    project = _project(_cable_document(two_cases=True))
    cable = project.scenarios[0].system.cable_assemblies[0]
    thinner = cable.construction.model_copy(update={"record_id": "thin-construction"})
    problem = _generated_problem(
        project,
        constructions=(
            ConstructionOption(option_id="z-base", construction=cable.construction),
            ConstructionOption(option_id="a-thin", construction=thinner),
        ),
        counts=(
            CountOption(option_id="z-two", count=2),
            CountOption(option_id="a-one", count=1),
        ),
    )

    evaluation = evaluate_optimization(
        problem,
        {_ref(project).project_fingerprint: project},
        context=default_run_context(),
    )

    assert len(evaluation.candidates) == 4
    assert [
        tuple(item.option_id for item in candidate.assignment)
        for candidate in evaluation.candidates
    ] == [
        ("a-thin", "a-one"),
        ("a-thin", "z-two"),
        ("z-base", "a-one"),
        ("z-base", "z-two"),
    ]
    assert [candidate.outcome for candidate in evaluation.candidates] == [
        "infeasible",
        "feasible",
        "infeasible",
        "feasible",
    ]
    assert len(evaluation.runs) == 8
    assert len({run.run_id for run in evaluation.runs}) == 8
    for candidate in evaluation.candidates:
        assert len(candidate.case_runs) == 2
        assert len({ref.run_artifact_hash for ref in candidate.case_runs}) == 2
        assert all(
            run.input.project_fingerprint == candidate.materialized_project_fingerprint
            for run in evaluation.runs
            if run.checksum in {ref.run_artifact_hash for ref in candidate.case_runs}
        )
    assert project.scenarios[0].system.cable_assemblies[0].count == 2
    assert isinstance(
        load_analysis_run(analysis_run_json(evaluation.runs[0])),
        type(evaluation.runs[0]),
    )


def test_invalid_generated_material_domain_keeps_diagnostics() -> None:
    project = _project(_cable_document())
    construction = project.scenarios[0].system.cable_assemblies[0].construction
    changed = construction.model_dump(mode="json")
    changed["record_id"] = "unsupported-low-heat-cable"
    for constituent in changed["constituents"]:
        model = constituent["material"]["conductivity_model"]
        model["conductivity"] = {"value": 0.01, "unit": "W/(m*K)"}
        model["temperature_domain"]["minimum"] = {"value": 0.2, "unit": "K"}
    option = ConstructionOption.model_validate_json(
        json.dumps({"option_id": "a-unsupported", "construction": changed}),
        strict=True,
    )
    problem = _generated_problem(
        project,
        constructions=(
            option,
            ConstructionOption(option_id="z-supported", construction=construction),
        ),
    )

    study = run_optimization(problem, {_ref(project).project_fingerprint: project})

    assert study.result.selected_candidate_id == "candidate-0002"
    assert len(study.runs) == 1
    candidate = study.result.candidates[0]
    assert candidate.outcome == "invalid"
    assert candidate.diagnostics
    assert candidate.objectives[0].value is None
    assert candidate.case_runs == ()
    assert study.result.candidates[1].objectives[0].value == pytest.approx(
        0.001224, abs=1e-15
    )


def test_authored_design_cannot_remove_fixed_payload_heat() -> None:
    baseline = _project(_authored_document())
    changed = _authored_document()
    changed["project_id"] = "less-payload-design"
    changed["scenarios"][0]["system"]["heat_sources"][0]["power"] = {
        "value": 0.0001,
        "unit": "W",
    }
    reduced = _project(changed)
    problem = _authored_problem((baseline, reduced))

    evaluation = evaluate_optimization(
        problem,
        {
            _ref(baseline).project_fingerprint: baseline,
            _ref(reduced).project_fingerprint: reduced,
        },
    )

    assert evaluation.candidates[0].outcome == "feasible"
    assert evaluation.candidates[1].outcome == "incomparable"
    assert evaluation.candidates[1].reason is not None
    assert "non-decision heat loads" in evaluation.candidates[1].reason
    assert evaluation.candidates[1].case_runs == ()


def test_unknown_metric_target_fails_before_search() -> None:
    project = _project(_cable_document())
    problem = _generated_problem(
        project,
        metric=MetricTarget(
            metric_id="stage_margin_w", case_id="nominal", target_id="not-a-stage"
        ),
    )
    with pytest.raises(OptimizationInputError, match="stage target"):
        materialize_candidates(problem, {_ref(project).project_fingerprint: project})


def test_cancellation_discards_all_partial_search_results() -> None:
    project = _project(_cable_document())
    problem = _generated_problem(
        project,
        counts=(
            CountOption(option_id="one", count=1),
            CountOption(option_id="two", count=2),
        ),
    )
    calls = 0

    def cancel_after_one() -> bool:
        nonlocal calls
        calls += 1
        return calls > 1

    evaluation = evaluate_optimization(
        problem,
        {_ref(project).project_fingerprint: project},
        cancelled=cancel_after_one,
    )
    assert evaluation.cancelled is True
    assert evaluation.candidates == ()
    assert evaluation.runs == ()


def test_catalog_option_is_pinned_and_resolved() -> None:
    project = _project(_cable_document())
    construction = project.scenarios[0].system.cable_assemblies[0].construction
    assert isinstance(construction, InlineCableRecord)
    manifest = CatalogManifestReference(
        catalog_id="test-cables",
        catalog_version="1.0.0",
        content_hash="sha256:" + "a" * 64,
        source_kind=SourceKind.BUNDLED,
        expected_evidence_status=EvidenceStatus.VERIFIED,
        expected_licensing_status=LicensingStatus.APPROVED,
    )
    option = ConstructionOption(
        option_id="catalog-cable",
        construction=RecordReference(
            catalog_id="test-cables",
            record_id=construction.record_id,
            record_version=construction.record_version,
        ),
        catalog_manifest=manifest,
    )
    problem = _generated_problem(project, constructions=(option,))
    registry = CatalogRegistry(
        (
            CatalogSnapshot(
                manifest, (CatalogRecordEntry(construction, ReviewDecision.APPROVED),)
            ),
        )
    )
    projects = {_ref(project).project_fingerprint: project}

    draft = materialize_candidates(problem, projects)[0]
    assert draft.project is not None
    assert draft.project.catalog_manifests == (manifest,)
    result = evaluate_optimization(problem, projects, catalog_registry=registry)
    assert result.candidates[0].outcome == "feasible"
    assert result.runs[0].catalog_snapshot

    unavailable = evaluate_optimization(problem, projects)
    assert unavailable.candidates[0].outcome == "evaluation_failed"
    assert unavailable.candidates[0].case_runs == ()


def test_constraint_equality_and_tolerance_are_recorded() -> None:
    project = _project(_cable_document())
    baseline = _generated_problem(project)
    first = evaluate_optimization(
        baseline, {_ref(project).project_fingerprint: project}
    )
    value = first.candidates[0].objectives[0].value
    assert value is not None
    problem = baseline.model_copy(
        update={
            "constraints": (
                OptimizationConstraint(
                    constraint_id="heat-upper",
                    metric=baseline.objectives[0].metric,
                    relation="le",
                    bound=value,
                    absolute_tolerance=0,
                ),
            )
        }
    )
    evaluation = evaluate_optimization(
        problem, {_ref(project).project_fingerprint: project}
    )
    assert evaluation.candidates[0].constraints[0].met is True
    assert evaluation.candidates[0].constraints[0].metric_value.value == value


@pytest.mark.parametrize(
    ("tolerance", "expected"),
    ((0.000023, False), (0.000025, True)),
)
def test_constraint_tolerance_changes_eligibility_without_changing_metric(
    tolerance: float, expected: bool
) -> None:
    source = _project(_cable_document())
    base = _generated_problem(source)
    problem = base.model_copy(
        update={
            "constraints": (
                OptimizationConstraint(
                    constraint_id="heat-upper",
                    metric=base.objectives[0].metric,
                    relation="le",
                    bound=0.0012,
                    absolute_tolerance=tolerance,
                ),
            )
        }
    )

    evaluation = evaluate_optimization(
        problem, {_ref(source).project_fingerprint: source}
    )
    candidate = evaluation.candidates[0]
    assert candidate.objectives[0].value == pytest.approx(0.001224, abs=1e-15)
    assert candidate.constraints[0].metric_value.value == candidate.objectives[0].value
    assert candidate.constraints[0].met is expected
    assert candidate.outcome == ("feasible" if expected else "infeasible")
