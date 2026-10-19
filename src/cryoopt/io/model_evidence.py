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
_CURRENT_V2_RESOURCE = "model_evidence.v2_1.json"
_COUNTED_RESOURCE = "model_evidence.counted.v1.json"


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
    resource = _CURRENT_V2_RESOURCE if run_schema_version == 2 else None
    return _snapshots(model_versions, run_schema_version, resource)


def _snapshots(
    model_versions: Mapping[str, str],
    run_schema_version: int,
    v2_resource: str | None,
    *,
    original: bool = False,
) -> tuple[ModelEvidenceSnapshot, ...]:
    # A run must match one entire published profile, including its card text.
    def profile(name: str) -> ModelEvidenceManifest:
        if original and name != _RESOURCE_NAMES[2]:
            name = name.removesuffix(".json") + ".original.json"
        return _load_resource(name)

    available = {item.model_id: item for item in profile(_RESOURCE_NAMES[1]).models}
    available.update(
        {item.model_id: item for item in profile(_COUNTED_RESOURCE).models}
    )
    if run_schema_version == 2:
        assert v2_resource is not None
        available.update({item.model_id: item for item in profile(v2_resource).models})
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
    """Accept only one complete current or legacy packaged evidence profile."""
    expected = load_model_evidence_snapshots(
        model_versions, run_schema_version=run_schema_version
    )
    if snapshots == expected:
        return
    if run_schema_version == 2 and snapshots == _snapshots(
        model_versions, 2, _RESOURCE_NAMES[2]
    ):
        return
    sources: tuple[str | None, ...] = (
        (_CURRENT_V2_RESOURCE, _RESOURCE_NAMES[2])
        if run_schema_version == 2
        else (None,)
    )
    for resource in sources:
        if snapshots == _snapshots(
            model_versions, run_schema_version, resource, original=True
        ):
            return
    raise ModelEvidenceMismatchError(
        "Run model evidence does not match a complete packaged authoritative manifest."
    )


def _load_resource(resource_name: str) -> ModelEvidenceManifest:
    try:
        payload = files("cryoopt").joinpath("resources", resource_name).read_bytes()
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
