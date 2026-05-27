"""Compare saved scientific outputs without changing their original identities."""

from cryoopt.analysis.reproducibility_values import (
    compatibility_values,
    nonnumeric_values,
    numeric_values,
)
from cryoopt.contracts.run import AnalysisRun


def scientific_results_match(previous: AnalysisRun, current: AnalysisRun) -> bool:
    """Require exact values; cross-version replacement ignores only engine version."""
    if previous.engine.package_version == current.engine.package_version:
        return previous.result_fingerprint == current.result_fingerprint
    previous_compatibility = compatibility_values(previous)
    current_compatibility = compatibility_values(current)
    previous_compatibility.pop("/engine/package_version")
    current_compatibility.pop("/engine/package_version")
    return (
        previous_compatibility == current_compatibility
        and numeric_values(previous) == numeric_values(current)
        and nonnumeric_values(previous) == nonnumeric_values(current)
    )
