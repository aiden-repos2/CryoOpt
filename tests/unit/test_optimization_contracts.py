"""Reject invalid search constraints and unsupported objectives."""

from typing import Any

import pytest
from pydantic import ValidationError

from cryoopt.contracts.catalog import (
    CatalogManifestReference,
    LicensingStatus,
    RecordReference,
    SourceKind,
)
from cryoopt.contracts.optimization_problem import (
    AuthoredDesignOption,
    ConstructionOption,
    CountOption,
    GeneratedCableDomain,
    InputProjectRef,
    MetricTarget,
    OptimizationConstraint,
    OptimizationObjective,
    OptimizationProblem,
)
from cryoopt.contracts.optimization_result import (
    CandidateResult,
    CaseRunReference,
    ConstraintResult,
    MetricValue,
    OptimizationResult,
    OptionAssignment,
    validate_result_against_problem,
)
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.study_requests import OperatingCase

HASH = "sha256:" + "a" * 64


def _source(project_id: str = "source") -> InputProjectRef:
    return InputProjectRef(project_id=project_id, project_fingerprint=HASH)


def _domain() -> GeneratedCableDomain:
    return GeneratedCableDomain(
        assembly_id="drive",
        construction_options=(
            ConstructionOption(
                option_id="ss",
                construction=RecordReference(
                    catalog_id="catalog", record_id="ss", record_version="1"
                ),
                catalog_manifest=CatalogManifestReference(
                    catalog_id="catalog",
                    catalog_version="1",
                    content_hash=HASH,
                    source_kind=SourceKind.BUNDLED,
                    expected_evidence_status=EvidenceStatus.UNREVIEWED,
                    expected_licensing_status=LicensingStatus.USER_SUPPLIED,
                ),
            ),
        ),
        count_options=(CountOption(option_id="four", count=4),),
    )


def _case() -> OperatingCase:
    return OperatingCase(
        case_id="nominal",
        workload_id="qubits-4",
        kind="nominal",
        required_for_design=True,
        required_stage_ids=("mxc",),
    )


def _metric() -> MetricTarget:
    return MetricTarget(metric_id="stage_margin_w", case_id="nominal", target_id="mxc")


def _problem(**updates: Any) -> OptimizationProblem:
    values: dict[str, Any] = {
        "problem_id": "study",
        "mode": "generated_cable",
        "source_project": _source(),
        "generated_cable": _domain(),
        "required_cases": (_case(),),
        "objectives": (OptimizationObjective(metric=_metric(), direction="max"),),
    }
    values.update(updates)
    return OptimizationProblem(**values)


def _candidate(**updates: Any) -> CandidateResult:
    values: dict[str, Any] = {
        "candidate_id": "ss-four",
        "assignment": (
            OptionAssignment(decision_id="construction", option_id="ss"),
            OptionAssignment(decision_id="count", option_id="four"),
        ),
        "source_project_fingerprint": HASH,
        "materialized_project_fingerprint": HASH,
        "case_runs": (
            CaseRunReference(
                case_id="nominal",
                scenario_id="nominal-scenario",
                run_id="run-1",
                run_artifact_hash=HASH,
                run_result_fingerprint=HASH,
                overall_requirements_met=True,
            ),
        ),
        "objectives": (MetricValue(metric=_metric(), value=0.001),),
        "outcome": "feasible",
    }
    values.update(updates)
    return CandidateResult(**values)


def _result(**updates: Any) -> OptimizationResult:
    values: dict[str, Any] = {
        "result_id": "study-result",
        "problem_fingerprint": HASH,
        "candidates": (_candidate(),),
        "selected_candidate_id": "ss-four",
        "combination_count": 1,
        "evaluated_count": 1,
        "completion_status": "complete",
        "result_fingerprint": HASH,
        "artifact_hash": HASH,
    }
    values.update(updates)
    return OptimizationResult(**values)


def test_generated_problem_and_result_roundtrip_without_mutability() -> None:
    problem = _problem()
    result = _result()
    validate_result_against_problem(problem, result)

    assert OptimizationProblem.model_validate_json(problem.model_dump_json()) == problem
    assert OptimizationResult.model_validate_json(result.model_dump_json()) == result
    with pytest.raises(ValidationError):
        problem.candidate_cap = 10  # type: ignore[misc]


def test_authored_mode_requires_only_complete_pinned_alternatives() -> None:
    authored = _problem(
        mode="authored",
        source_project=None,
        generated_cable=None,
        authored_designs=(
            AuthoredDesignOption(option_id="design-a", project=_source()),
        ),
    )
    assert authored.combination_count == 1
    with pytest.raises(ValueError, match="cannot mix generated decisions"):
        authored.model_copy(update={"generated_cable": _domain()})


def test_authored_options_cannot_alias_one_scientific_project() -> None:
    with pytest.raises(ValueError, match="distinct project fingerprints"):
        _problem(
            mode="authored",
            source_project=None,
            generated_cable=None,
            authored_designs=(
                AuthoredDesignOption(option_id="a", project=_source("first")),
                AuthoredDesignOption(option_id="b", project=_source("second")),
            ),
        )


def test_catalog_construction_requires_a_matching_manifest_pin() -> None:
    option = _domain().construction_options[0]
    with pytest.raises(ValueError, match="matching manifest pin"):
        option.model_copy(update={"catalog_manifest": None})


def test_oversized_domain_is_rejected_before_evaluation() -> None:
    domain = _domain().model_copy(
        update={
            "count_options": tuple(
                CountOption(option_id=f"count-{i}", count=i + 1) for i in range(501)
            )
        }
    )
    with pytest.raises(ValueError, match="501 combinations exceed candidate cap 500"):
        _problem(generated_cable=domain)


@pytest.mark.parametrize(
    "metric_id,target_id",
    [
        ("stage_margin_w", None),
        ("cable_mass_kg", None),
        ("ownership_total", "mxc"),
        ("redesigned_equilibrium_temperature_k", None),
    ],
)
def test_metric_registry_rejects_unsupported_or_misaddressed_targets(
    metric_id: str, target_id: str | None
) -> None:
    with pytest.raises(ValueError):
        MetricTarget.model_validate(
            {"metric_id": metric_id, "case_id": "nominal", "target_id": target_id}
        )


def test_metric_must_reference_a_required_case() -> None:
    with pytest.raises(ValueError, match="required case"):
        _problem(
            objectives=(
                OptimizationObjective(
                    metric=MetricTarget(metric_id="ownership_total", case_id="unknown"),
                    direction="min",
                ),
            )
        )


def test_generated_cable_cost_is_rejected_without_candidate_specific_prices() -> None:
    with pytest.raises(ValueError, match="candidate-specific costs"):
        _problem(
            objectives=(
                OptimizationObjective(
                    metric=MetricTarget(metric_id="ownership_total", case_id="nominal"),
                    direction="min",
                ),
            )
        )


def test_equality_at_constraint_bound_uses_declared_tolerance() -> None:
    constraint = OptimizationConstraint(
        constraint_id="margin-floor",
        metric=_metric(),
        relation="ge",
        bound=0.0011,
        absolute_tolerance=0.0001,
    )
    result = ConstraintResult(
        constraint=constraint,
        metric_value=MetricValue(metric=_metric(), value=0.001),
        met=True,
    )
    assert result.met is True
    with pytest.raises(ValueError, match="bound and tolerance"):
        result.model_copy(update={"met": False})


def test_constraint_tolerance_cannot_overflow_to_unbounded_pass() -> None:
    with pytest.raises(ValueError, match="must remain finite"):
        OptimizationConstraint(
            constraint_id="overflow",
            metric=_metric(),
            relation="le",
            bound=1e308,
            absolute_tolerance=1e308,
        )


def test_feasible_candidate_requires_all_case_checks_and_objectives() -> None:
    with pytest.raises(ValueError, match="passed operating cases"):
        _candidate(
            case_runs=tuple(
                run.model_copy(update={"overall_requirements_met": None})
                for run in _candidate().case_runs
            )
        )
    with pytest.raises(ValueError, match="objective values"):
        _candidate(
            objectives=(MetricValue(metric=_metric(), missing_reason="unavailable"),)
        )


def test_result_selection_and_problem_links_are_verified() -> None:
    with pytest.raises(ValueError, match="selected candidates must be feasible"):
        _result(selected_candidate_id="missing")
    with pytest.raises(ValueError, match="objective vector"):
        validate_result_against_problem(
            _problem(),
            _result(
                candidates=(
                    _candidate(
                        objectives=(
                            MetricValue(
                                metric=MetricTarget(
                                    metric_id="ownership_total", case_id="nominal"
                                ),
                                value=1.0,
                            ),
                        )
                    ),
                )
            ),
        )


def test_complete_result_cannot_repeat_one_assignment_and_omit_another() -> None:
    problem = _problem(
        generated_cable=_domain().model_copy(
            update={
                "count_options": (
                    CountOption(option_id="four", count=4),
                    CountOption(option_id="five", count=5),
                )
            }
        )
    )
    duplicate = _candidate(candidate_id="ss-four-duplicate")
    result = _result(
        candidates=(_candidate(), duplicate),
        combination_count=2,
        evaluated_count=2,
    )
    with pytest.raises(ValueError, match="assignments must be unique"):
        validate_result_against_problem(problem, result)


def test_cancelled_result_cannot_seal_partial_evaluation() -> None:
    with pytest.raises(ValueError, match="cancelled study cannot seal partial"):
        _result(completion_status="cancelled")
