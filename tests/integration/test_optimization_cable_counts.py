"""Analytical cable counts independently check exact finite-choice rankings."""

from pathlib import Path

import pytest
from tests.integration._optimization_support import (
    cable_document,
    generated_problem,
    project,
    ref,
)

from cryoopt.application.optimization_bundle import (
    load_optimization_study,
    save_optimization_study,
)
from cryoopt.application.optimization_study_validation import verify_optimization_study
from cryoopt.application.optimization_workflow import (
    OptimizationStudy,
    run_optimization,
)
from cryoopt.contracts.optimization_problem import (
    ConstructionOption,
    CountOption,
    MetricTarget,
    OptimizationObjective,
)

# GLD-002 has 0.000612 W of net 50 K heat and 0.009 kg of mass per cable.
# Two channels are required, and the 50 K capacity is 0.002 W.
_EXPECTED = {
    "a-under": (1, "infeasible", 0.000612, 0.009),
    "b-min": (2, "feasible", 0.001224, 0.018),
    "c-trade": (3, "feasible", 0.001836, 0.027),
    "d-over": (4, "infeasible", 0.002448, 0.036),
}


def _study(*, tie: bool = False, pareto: bool = False) -> OptimizationStudy:
    source = project(cable_document())
    counts = tuple(
        CountOption(option_id=option_id, count=count)
        for option_id, (count, _, _, _) in _EXPECTED.items()
    )
    constructions = None
    if tie:
        cable = source.scenarios[0].system.cable_assemblies[0]
        alternate = cable.construction.model_copy(update={"record_id": "same-physics"})
        constructions = (
            ConstructionOption(option_id="a-base", construction=cable.construction),
            ConstructionOption(option_id="z-alias", construction=alternate),
        )
        counts = (CountOption(option_id="two", count=2),)
    problem = generated_problem(source, constructions=constructions, counts=counts)
    if pareto:
        problem = problem.model_copy(
            update={
                "objectives": (
                    problem.objectives[0],
                    OptimizationObjective(
                        metric=MetricTarget(
                            metric_id="cable_mass_kg",
                            case_id="nominal",
                            target_id="intercept-cable",
                        ),
                        direction="max",
                    ),
                )
            }
        )
    return run_optimization(problem, {ref(source).project_fingerprint: source})


def test_hand_calculated_counts_select_unique_eligible_optimum() -> None:
    study = _study()
    assert study.result.selected_candidate_id == "candidate-0002"
    assert study.result.combination_count == 4
    assert study.result.evaluated_count == 4
    assert len(study.runs) == 4
    by_hash = {run.checksum: run for run in study.runs}
    for candidate, (option_id, (count, outcome, heat, _)) in zip(
        study.result.candidates, _EXPECTED.items(), strict=True
    ):
        assert candidate.assignment[1].option_id == option_id
        assert candidate.outcome == outcome
        assert candidate.objectives[0].value == pytest.approx(heat, abs=1e-15)
        run = by_hash[candidate.case_runs[0].run_artifact_hash]
        assert (
            run.input.calculation_scenario_snapshot.system.cable_assemblies[0].count
            == count
        )
        stage = next(
            item for item in run.stage_balances if item.stage_id == "stage-50k"
        )
        assert stage.cooling_required_w == candidate.objectives[0].value
        assert stage.cooling_required_w == pytest.approx(heat, abs=1e-15)
    verify_optimization_study(study)


def test_equal_physics_uses_declared_option_id_to_break_single_objective_tie() -> None:
    study = _study(tie=True)
    assert study.result.selected_candidate_id == "candidate-0001"
    values = [candidate.objectives[0].value for candidate in study.result.candidates]
    assert values[0] == values[1]
    assert values[0] == pytest.approx(0.001224, abs=1e-15)
    assert [
        candidate.assignment[0].option_id for candidate in study.result.candidates
    ] == [
        "a-base",
        "z-alias",
    ]
    verify_optimization_study(study)


def test_hand_calculated_pareto_survives_reopen(tmp_path: Path) -> None:
    study = _study(pareto=True)
    assert study.result.selected_candidate_id is None
    assert study.result.pareto_candidate_ids == (
        "candidate-0002",
        "candidate-0003",
    )
    by_hash = {run.checksum: run for run in study.runs}
    for candidate, (option_id, (_, outcome, heat, mass)) in zip(
        study.result.candidates, _EXPECTED.items(), strict=True
    ):
        assert candidate.assignment[1].option_id == option_id
        assert candidate.outcome == outcome
        assert candidate.objectives[0].value == pytest.approx(heat, abs=1e-15)
        assert candidate.objectives[1].value == pytest.approx(mass, abs=1e-15)
        run = by_hash[candidate.case_runs[0].run_artifact_hash]
        assert run.cable_results[0].trade is not None
        assert run.cable_results[0].trade.mass_kg == candidate.objectives[1].value
    destination = tmp_path / "cable-counts"
    save_optimization_study(destination, study)
    reopened = load_optimization_study(destination)
    assert reopened.result == study.result
    verify_optimization_study(reopened)
