"""Source-linked ownership-basis details from saved candidate runs."""

from collections.abc import Mapping

from cryoopt.contracts.optimization_problem import OptimizationProblem
from cryoopt.contracts.optimization_result import CandidateResult, OptimizationResult
from cryoopt.contracts.optimization_saved_basis import SavedCostBasis
from cryoopt.visualization.view_cells import ViewSource, source_cell
from cryoopt.visualization.view_types import TableColumn, ViewRow, ViewSpec


def cost_basis_notice(
    problem: OptimizationProblem,
    result: OptimizationResult,
    bases: Mapping[tuple[str, int], SavedCostBasis],
) -> tuple[str, ...]:
    if not any(
        item.metric.metric_id == "ownership_total" for item in problem.objectives
    ):
        return ()
    selected = (
        (result.selected_candidate_id,)
        if result.selected_candidate_id is not None
        else result.pareto_candidate_ids
    )
    identities = {
        basis.identity
        for (candidate_id, _), basis in bases.items()
        if candidate_id in selected
    }
    if len(identities) == 1:
        currency, price_year, horizon = next(iter(identities))
        return (
            f"Ownership basis: {currency}, {price_year} price year, "
            f"{horizon:g}-year horizon (linked run).",
        )
    return ("Ownership currency, price year, and horizon require the linked run.",)


def cost_basis_table(
    result: OptimizationResult,
    source: ViewSource,
    bases: Mapping[tuple[str, int], SavedCostBasis],
) -> ViewSpec:
    fields = (
        ("candidate_id", "Candidate"),
        ("case_id", "Operating case"),
        ("currency", "Currency"),
        ("price_year", "Price year"),
        ("horizon_years", "Horizon (years)"),
        ("run_id", "Analysis run"),
    )
    rows = []
    for candidate_index, candidate in enumerate(result.candidates):
        for objective_index in range(len(candidate.objectives)):
            basis = bases.get((candidate.candidate_id, objective_index))
            if basis is None:
                continue
            row_id = f"{candidate.candidate_id}:{objective_index}"
            run_source = ViewSource(
                basis.run.checksum,
                {
                    "study_results": {
                        "cost": basis.cost.model_dump(mode="json", exclude_none=False)
                    }
                },
            )
            cells = (
                source_cell(
                    source,
                    f"cost-basis:{row_id}:candidate_id",
                    f"/candidates/{candidate_index}/candidate_id",
                ),
                source_cell(
                    source,
                    f"cost-basis:{row_id}:case_id",
                    f"/candidates/{candidate_index}/objectives/{objective_index}/metric/case_id",
                ),
                *(
                    source_cell(
                        run_source,
                        f"cost-basis:{row_id}:{field}",
                        f"/study_results/cost/{field}",
                    )
                    for field in ("currency", "price_year", "horizon_years")
                ),
                source_cell(
                    source,
                    f"cost-basis:{row_id}:run_id",
                    _run_id_path(candidate, candidate_index, basis.run.run_id),
                ),
            )
            rows.append(ViewRow(row_id, cells))
    return ViewSpec(
        "optimization-cost-basis",
        "table",
        "Ownership cost basis",
        result.checksum,
        result.result_fingerprint,
        tuple(TableColumn(*field) for field in fields),
        tuple(rows),
        notices=("Cost basis fields come from each candidate's linked saved run.",),
    )


def _run_id_path(candidate: CandidateResult, candidate_index: int, run_id: str) -> str:
    for index, reference in enumerate(candidate.case_runs):
        if reference.run_id == run_id:
            return f"/candidates/{candidate_index}/case_runs/{index}/run_id"
    raise ValueError("cost basis run is not linked to candidate")


__all__ = ["cost_basis_notice", "cost_basis_table"]
