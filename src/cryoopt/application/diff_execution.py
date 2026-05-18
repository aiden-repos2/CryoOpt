"""Keep the original runs available to charts and reports."""

from dataclasses import dataclass

from cryoopt.contracts.diff import ScenarioDiff
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.validation import ValidationReport


@dataclass(frozen=True, slots=True)
class DiffExecution:
    """A scenario diff and the run or validation report for each scenario."""

    comparison: ScenarioDiff
    runs: tuple[AnalysisRun, ...]
    validation_reports: tuple[ValidationReport, ...]

    @property
    def diff(self) -> ScenarioDiff:
        return self.comparison
