"""Compare saved scientific outputs without changing their original identities."""

from cryoopt.analysis.reproducibility_values import (
    compatibility_values,
    nonnumeric_values,
    numeric_values,
)
from cryoopt.contracts.run import AnalysisRun
from cryoopt.io.model_evidence import load_model_evidence_snapshots
from cryoopt.io.run_integrity import identities_match, verify_run_model_evidence


def _registered_card_update(previous: AnalysisRun, current: AnalysisRun) -> bool:
    """The original v1 card set and the current set are both shipped with the app."""
    if previous.run_schema_version != 1 or current.run_schema_version != 1:
        return False
    if not identities_match(previous) or not identities_match(current):
        return False
    versions = {s.model_id: s.model_version for s in previous.evidence_snapshot}
    try:
        verify_run_model_evidence(previous)
        verify_run_model_evidence(current)
        return current.evidence_snapshot == load_model_evidence_snapshots(versions)
    except ValueError:
        return False


def scientific_results_match(previous: AnalysisRun, current: AnalysisRun) -> bool:
    """Check every output and status exactly, including across package versions."""
    if previous.engine.package_version == current.engine.package_version:
        return previous.result_fingerprint == current.result_fingerprint
    previous_compatibility = compatibility_values(previous)
    current_compatibility = compatibility_values(current)
    previous_compatibility.pop("/engine/package_version")
    current_compatibility.pop("/engine/package_version")
    if previous.evidence_snapshot != current.evidence_snapshot:
        if not _registered_card_update(previous, current):
            return False
        # Only the verified card checksums can differ. Compare all other metadata.
        for entry in current.evidence_snapshot:
            key = f"/evidence_snapshot/{entry.model_id}/model_card/artifact_hash"
            previous_compatibility.pop(key)
            current_compatibility.pop(key)
    return (
        previous_compatibility == current_compatibility
        and numeric_values(previous) == numeric_values(current)
        and nonnumeric_values(previous) == nonnumeric_values(current)
    )
