"""Immutable normalized input selected for a future analysis call."""

from dataclasses import dataclass

from cryoopt.domain.project import NormalizedProject
from cryoopt.domain.system import ScenarioInputs


@dataclass(frozen=True, slots=True)
class AnalysisContext:
    project: NormalizedProject
    scenario: ScenarioInputs
    source_artifact_hash: str
    input_fingerprint: str

    @property
    def source_checksum(self) -> str:
        return self.source_artifact_hash

    @property
    def scenario_id(self) -> str:
        return self.scenario.scenario_id
