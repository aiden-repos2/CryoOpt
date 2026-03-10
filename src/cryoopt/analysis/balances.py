"""Assemble stage and system balances from component evaluations."""

from cryoopt.analysis.results import (
    BalanceEvaluation,
    ComponentEvaluation,
    ordered_diagnostics,
)
from cryoopt.analysis.stage_balances import evaluate_unranked_stage_balances
from cryoopt.analysis.system_balances import finalize_system_balance
from cryoopt.domain.system import ScenarioInputs


def evaluate_balances(
    scenario: ScenarioInputs,
    components: ComponentEvaluation,
) -> BalanceEvaluation:
    """Aggregate immutable component results into rated system balances."""
    stages, stage_diagnostics = evaluate_unranked_stage_balances(
        scenario, components
    )
    ranked_stages, system, system_diagnostics = finalize_system_balance(
        stages, components.contributions
    )
    return BalanceEvaluation(
        stage_balances=ranked_stages,
        system_balance=system,
        diagnostics=ordered_diagnostics(
            stage_diagnostics,
            system_diagnostics,
        ),
    )
