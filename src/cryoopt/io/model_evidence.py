"""Check saved model references against the packaged model cards."""

from collections.abc import Mapping
from importlib.resources import files

from cryoopt.contracts.model_evidence import ModelEvidenceManifest
from cryoopt.contracts.provenance import EvidenceReference, EvidenceStatus
from cryoopt.contracts.run import ModelEvidenceSnapshot

_RESOURCE_NAMES = {
    1: "model_evidence.v1.json",
    2: "model_evidence.v2.json",
}


class ModelEvidenceUnavailableError(ValueError):
    """A selected model/version has no exact packaged evidence record."""


class ModelEvidenceMismatchError(ValueError):
    """A run's evidence pins differ from the authoritative packaged resource."""


class PackagedEvidenceError(RuntimeError):
    """The trusted packaged evidence resource is absent or malformed."""


def load_model_evidence_snapshots(
    model_versions: Mapping[str, str],
    *,
    run_schema_version: int = 1,
) -> tuple[ModelEvidenceSnapshot, ...]:
    """Return exact, ordered draft evidence for selected model versions."""
    if run_schema_version not in _RESOURCE_NAMES:
        raise ModelEvidenceUnavailableError("Unsupported run evidence version.")
    available = {item.model_id: item for item in _load_manifest(1).models}
    if run_schema_version == 2:
        available.update({item.model_id: item for item in _load_manifest(2).models})
    snapshots = []
    for model_id, model_version in sorted(model_versions.items()):
        entry = available.get(model_id)
        if entry is None or entry.model_version != model_version:
            raise ModelEvidenceUnavailableError(
                f"No packaged evidence for {model_id}@{model_version}."
            )
        snapshots.append(
            ModelEvidenceSnapshot(
                model_id=entry.model_id,
                model_version=entry.model_version,
                model_card=EvidenceReference(
                    evidence_id=entry.model_id,
                    version=entry.card_version,
                    artifact_hash=entry.card_hash,
                    status=EvidenceStatus.NOT_ASSESSED,
                    applicability_note=entry.applicability_note,
                ),
                validation_evidence=(),
            )
        )
    return tuple(snapshots)


def verify_model_evidence_snapshots(
    model_versions: Mapping[str, str],
    snapshots: tuple[ModelEvidenceSnapshot, ...],
    *,
    run_schema_version: int = 1,
) -> None:
    """Require exact equality with the packaged record for each selected model."""
    expected = load_model_evidence_snapshots(
        model_versions, run_schema_version=run_schema_version
    )
    if snapshots != expected:
        raise ModelEvidenceMismatchError(
            "Run model evidence does not match the packaged authoritative manifest."
        )


def _load_manifest(run_schema_version: int) -> ModelEvidenceManifest:
    try:
        payload = (
            files("cryoopt")
            .joinpath("resources", _RESOURCE_NAMES[run_schema_version])
            .read_bytes()
        )
    except OSError as exc:
        raise PackagedEvidenceError(
            "Packaged evidence manifest is unavailable."
        ) from exc
    try:
        return ModelEvidenceManifest.model_validate_json(payload, strict=True)
    except (RecursionError, ValueError) as exc:
        raise PackagedEvidenceError("Packaged evidence manifest is invalid.") from exc


__all__ = [
    "ModelEvidenceMismatchError",
    "ModelEvidenceUnavailableError",
    "PackagedEvidenceError",
    "load_model_evidence_snapshots",
    "verify_model_evidence_snapshots",
]
