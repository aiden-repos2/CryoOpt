"""Optional scenario studies and comparable operating-case requirements."""

from typing import Literal

from pydantic import Field, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.identifiers import Identifier, duplicate_values
from cryoopt.contracts.study_cost import CostRequest
from cryoopt.contracts.study_devices import DeviceStudyRequest
from cryoopt.contracts.study_fit import ResponseFitRequest
from cryoopt.contracts.study_flow import CirculationRequest, EnvelopeRequest

RequiredStudyConstraint = Literal[
    "qubit_population", "readout_occupation", "circulation", "reserve"
]


class ChannelRequirement(FrozenContract):
    channel_kind: Identifier
    count: int = Field(ge=1)
    cable_assembly_ids: tuple[Identifier, ...] = ()


class OperatingCase(FrozenContract):
    case_id: Identifier
    workload_id: Identifier
    kind: Literal["nominal", "adverse", "other"]
    required_for_design: bool
    required_channels: tuple[ChannelRequirement, ...] = ()
    required_stage_ids: tuple[Identifier, ...] = ()
    required_study_constraints: tuple[RequiredStudyConstraint, ...] = ()

    @model_validator(mode="after")
    def unique_requirements(self) -> "OperatingCase":
        if duplicate_values(
            tuple(item.channel_kind for item in self.required_channels)
        ):
            raise ValueError("operating-case channel kinds must be unique")
        for requirement in self.required_channels:
            if duplicate_values(requirement.cable_assembly_ids):
                raise ValueError("channel cable assembly IDs must be unique")
        assigned_ids = tuple(
            cable_id
            for requirement in self.required_channels
            for cable_id in requirement.cable_assembly_ids
        )
        if duplicate_values(assigned_ids):
            raise ValueError("a cable assembly cannot satisfy multiple channel kinds")
        if duplicate_values(self.required_stage_ids):
            raise ValueError("required stage IDs must be unique")
        if len(set(self.required_study_constraints)) != len(
            self.required_study_constraints
        ):
            raise ValueError("required study constraints must be unique")
        if "reserve" in self.required_study_constraints and not self.required_stage_ids:
            raise ValueError("required reserve needs at least one required stage")
        return self


class StudyRequests(FrozenContract):
    device: DeviceStudyRequest | None = None
    fit: ResponseFitRequest | None = None
    circulation: CirculationRequest | None = None
    envelope: EnvelopeRequest | None = None
    cost: CostRequest | None = None

    @model_validator(mode="after")
    def require_request(self) -> "StudyRequests":
        if all(
            item is None
            for item in (
                self.device,
                self.fit,
                self.circulation,
                self.envelope,
                self.cost,
            )
        ):
            raise ValueError("study must contain at least one request")
        return self
