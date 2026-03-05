"""Project contract to typed immutable SI inputs."""

from cryoopt.contracts.project import ModelPolicy, Scenario, SystemProject
from cryoopt.domain.system import (
    ModelPolicyInputs,
    NormalizedProjectInputs,
    ScenarioInputs,
)
from cryoopt.normalization.system import (
    normalize_analysis_settings,
    normalize_system,
)


def normalize_project_inputs(project: SystemProject) -> NormalizedProjectInputs:
    policy = _normalize_model_policy(project.model_policy)
    scenarios = tuple(
        sorted(
            (normalize_scenario(scenario, policy) for scenario in project.scenarios),
            key=lambda item: item.scenario_id,
        )
    )
    return NormalizedProjectInputs(project_id=project.project_id, scenarios=scenarios)


def normalize_scenario(
    scenario: Scenario, model_policy: ModelPolicyInputs
) -> ScenarioInputs:
    return ScenarioInputs(
        scenario_id=scenario.scenario_id,
        system=normalize_system(scenario.system),
        analysis_settings=normalize_analysis_settings(scenario.analysis_settings),
        model_policy=model_policy,
    )


def _normalize_model_policy(policy: ModelPolicy) -> ModelPolicyInputs:
    return ModelPolicyInputs(
        numerical_policy_id=policy.numerical_policy.policy_id,
        numerical_policy_version=policy.numerical_policy.version,
        physical_constants_version=policy.physical_constants_version,
        model_versions=tuple(sorted(policy.model_versions.items())),
    )
