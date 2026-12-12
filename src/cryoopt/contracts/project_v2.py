"""Version-two project intent with optional system-scoped studies."""

from typing import Literal

from pydantic import Field, model_validator

from cryoopt.constants import PHYSICAL_CONSTANTS_VERSION_V2
from cryoopt.contracts.identifiers import Identifier, duplicate_values
from cryoopt.contracts.model_selections import SYSTEM_MODEL_IDS, selected_model_versions
from cryoopt.contracts.project import Scenario, SystemProject
from cryoopt.contracts.response_datasets import (
    PlateResponseDataset,
    ResponseDataset,
)
from cryoopt.contracts.study_requests import OperatingCase, StudyRequests
from cryoopt.contracts.thermal_nodes import NodeRole
from cryoopt.validation_limits import MAX_SCENARIOS


class ScenarioV2(Scenario):
    installation_id: Identifier | None = None
    operating_configuration_id: Identifier | None = None
    operating_state_id: Identifier | None = None
    operating_case: OperatingCase | None = None
    study: StudyRequests | None = None

    @model_validator(mode="after")
    def validate_study_stage_links(self) -> "ScenarioV2":
        stage_ids = {
            node.node_id
            for node in self.system.nodes
            if node.role is NodeRole.REFRIGERATED_STAGE
        }
        if self.operating_case is not None and not set(
            self.operating_case.required_stage_ids
        ).issubset(stage_ids):
            raise ValueError("operating case requires an unknown refrigerated stage")
        if self.operating_case is not None:
            cable_ids = {item.cable_id for item in self.system.cable_assemblies}
            for requirement in self.operating_case.required_channels:
                if not set(requirement.cable_assembly_ids).issubset(cable_ids):
                    raise ValueError("channel requirement refers to an unknown cable")
        if self.study is None:
            return self
        device = self.study.device
        linked_stages = (
            (device.qubit.stage_id,) if device and device.qubit else ()
        ) + ((device.readout.stage_id,) if device and device.readout else ())
        if self.study.circulation is not None:
            linked_stages += (self.study.circulation.mxc_stage_id,)
        if not set(linked_stages).issubset(stage_ids):
            raise ValueError("study request references an unknown refrigerated stage")
        return self


class SystemProjectV2(SystemProject):
    schema_version: Literal[2] = 2  # type: ignore[assignment]
    scenarios: tuple[ScenarioV2, ...] = Field(min_length=1, max_length=MAX_SCENARIOS)
    response_datasets: tuple[ResponseDataset, ...] = ()

    def _validate_model_policy(self) -> None:
        selected: dict[str, str] = {}
        has_advanced_request = False
        for scenario in self.scenarios:
            for model_id, version in selected_model_versions(scenario.system):
                prior = selected.get(model_id)
                if prior is not None and prior != version:
                    raise ValueError("one model ID cannot select different versions")
                selected[model_id] = version
        for scenario in self.scenarios:
            study = scenario.study
            if study is None:
                continue
            for request in (
                study.device,
                study.fit,
                study.circulation,
                study.envelope,
                study.cost,
            ):
                if request is None:
                    continue
                has_advanced_request = True
                prior = selected.get(request.model_id)
                if prior is not None and prior != request.model_version:
                    raise ValueError("one model ID cannot select different versions")
                selected[request.model_id] = request.model_version
        selected_ids = SYSTEM_MODEL_IDS | set(selected)
        pinned = self.model_policy.model_versions
        if set(pinned) != selected_ids:
            raise ValueError("model policy must list exactly the selected model IDs")
        if any(pinned[model_id] != version for model_id, version in selected.items()):
            raise ValueError("advanced model-policy version does not match its request")
        if (
            has_advanced_request
            and self.model_policy.physical_constants_version
            != PHYSICAL_CONSTANTS_VERSION_V2
        ):
            raise ValueError("advanced studies require the version 2 constants")

    @model_validator(mode="after")
    def validate_datasets_and_fits(self) -> "SystemProjectV2":
        if duplicate_values(tuple(item.dataset_id for item in self.response_datasets)):
            raise ValueError("response dataset IDs must be unique")
        datasets = {item.dataset_id: item for item in self.response_datasets}
        for scenario in self.scenarios:
            fit = scenario.study.fit if scenario.study is not None else None
            if fit is None:
                continue
            dataset = datasets.get(fit.dataset_id)
            if dataset is None:
                raise ValueError("fit request references an unknown response dataset")
            fit.check_acceptance(dataset)
            source_context = (
                dataset.installation_id,
                dataset.operating_configuration_id,
                dataset.operating_state_id,
            )
            scenario_context = (
                scenario.installation_id,
                scenario.operating_configuration_id,
                scenario.operating_state_id,
            )
            if scenario_context != source_context:
                raise ValueError("fit dataset does not match scenario configuration")
            stage_ids = {
                node.node_id
                for node in scenario.system.nodes
                if node.role is NodeRole.REFRIGERATED_STAGE
            }
            if dataset.target_stage_id not in stage_ids:
                raise ValueError("fit dataset target stage is absent from scenario")
            is_plate = isinstance(dataset, PlateResponseDataset)
            if any(
                family.startswith("plate_") != is_plate
                for family in fit.candidate_families
            ):
                raise ValueError("fit families must match plate or MXC dataset kind")
        return self
