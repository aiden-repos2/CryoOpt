"""Check that the selected scenarios share a baseline and model settings."""

from dataclasses import fields

from cryoopt.analysis.diff_diagnostics import diff_diagnostic
from cryoopt.analysis.diff_models import (
    ComparableScenario,
    DiffBasis,
    ScenarioOutcome,
)
from cryoopt.contracts.diagnostics import Diagnostic, Severity


def validate_diff_request(
    outcomes: tuple[ScenarioOutcome, ...],
    baseline_scenario_id: str,
) -> tuple[ScenarioOutcome | None, tuple[Diagnostic, ...]]:
    diagnostics: list[Diagnostic] = []
    if len(outcomes) < 2:
        diagnostics.append(
            diff_diagnostic(
                "COMPARISON_REQUIRES_MULTIPLE_SCENARIOS",
                "At least two scenario outcomes are required.",
                "/outcomes",
                severity=Severity.ERROR,
            )
        )
    duplicates = _duplicates(tuple(item.scenario_id for item in outcomes))
    for scenario_id in duplicates:
        diagnostics.append(
            diff_diagnostic(
                "COMPARISON_SCENARIO_DUPLICATE",
                "Select each scenario only once.",
                f"/outcomes/{scenario_id}",
                object_id=scenario_id,
                severity=Severity.ERROR,
            )
        )
    baseline_matches = tuple(
        item for item in outcomes if item.scenario_id == baseline_scenario_id
    )
    if not baseline_matches:
        diagnostics.append(
            diff_diagnostic(
                "COMPARISON_BASELINE_MISSING",
                "The selected baseline is not present in the outcomes.",
                "/baseline_scenario_id",
                severity=Severity.ERROR,
            )
        )
    if diagnostics:
        return None, tuple(diagnostics)

    baseline = baseline_matches[0]
    for outcome in outcomes:
        mismatch = differing_basis_fields(baseline.basis, outcome.basis)
        if not mismatch:
            mismatch = _differing_capacity_basis_fields(baseline, outcome)
        if mismatch:
            diagnostics.append(
                diff_diagnostic(
                    "COMPARISON_INCOMPATIBLE_RUN",
                    "This scenario and the baseline use different assumptions.",
                    f"/outcomes/{outcome.scenario_id}/basis",
                    object_id=outcome.scenario_id,
                    severity=Severity.ERROR,
                    context={"differing_fields": list(mismatch)},
                )
            )
    return baseline, tuple(diagnostics)


def differing_basis_fields(
    baseline: DiffBasis, candidate: DiffBasis
) -> tuple[str, ...]:
    return tuple(
        field.name
        for field in fields(DiffBasis)
        if getattr(baseline, field.name) != getattr(candidate, field.name)
    )


def _differing_capacity_basis_fields(
    baseline: ScenarioOutcome, candidate: ScenarioOutcome
) -> tuple[str, ...]:
    if not isinstance(baseline, ComparableScenario) or not isinstance(
        candidate, ComparableScenario
    ):
        return ()
    baseline_stages = {item.stage_id: item for item in baseline.stage_balances}
    candidate_stages = {item.stage_id: item for item in candidate.stage_balances}
    labels = []
    for stage_id in sorted(baseline_stages.keys() & candidate_stages.keys()):
        baseline_basis = baseline_stages[stage_id].capacity_basis
        candidate_basis = candidate_stages[stage_id].capacity_basis
        if (
            baseline_basis is not None
            and candidate_basis is not None
            and baseline_basis is not candidate_basis
        ):
            labels.append(f"capacity_basis[{stage_id}]")
    return tuple(labels)


def _duplicates(values: tuple[str, ...]) -> tuple[str, ...]:
    seen: set[str] = set()
    duplicates: set[str] = set()
    for value in values:
        if value in seen:
            duplicates.add(value)
        seen.add(value)
    return tuple(sorted(duplicates))
