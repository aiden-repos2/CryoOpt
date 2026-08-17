"""Version-two run envelope with typed optional study results."""

from typing import Literal

from cryoopt.contracts.project_v2 import ScenarioV2, SystemProjectV2
from cryoopt.contracts.run import AnalysisRun, RunInput
from cryoopt.contracts.study_results import StudyResults


class RunInputV2(RunInput):
    source_project_snapshot: SystemProjectV2
    calculation_scenario_snapshot: ScenarioV2


class AnalysisRunV2(AnalysisRun):
    run_schema_version: Literal[2] = 2  # type: ignore[assignment]
    input: RunInputV2
    study_results: StudyResults
