"""Record the model and catalog versions behind each outcome."""

from cryoopt.analysis.diff_models import DiffBasis
from cryoopt.contracts.diff import (
    DiffBasisSnapshot,
    DiffCatalogManifest,
    DiffModelVersion,
)
from cryoopt.contracts.run import EngineIdentity


def diff_basis_snapshot(basis: DiffBasis) -> DiffBasisSnapshot:
    return DiffBasisSnapshot(
        project_id=basis.project_id,
        source_artifact_hash=basis.source_checksum,
        project_fingerprint=basis.project_fingerprint,
        fingerprint_policy=basis.fingerprint_policy,
        engine=EngineIdentity(
            package_version=basis.engine.package_version,
            build_id=basis.engine.build_id,
        ),
        model_versions=tuple(
            DiffModelVersion(model_id=model_id, model_version=model_version)
            for model_id, model_version in basis.model_versions
        ),
        catalog_manifests=tuple(
            DiffCatalogManifest(
                catalog_id=item.catalog_id,
                catalog_version=item.catalog_version,
                manifest_hash=item.manifest_hash,
            )
            for item in basis.catalog_manifests
        ),
        numerical_policy_id=basis.numerical_policy_id,
        numerical_policy_version=basis.numerical_policy_version,
        physical_constants_version=basis.physical_constants_version,
    )


__all__ = ["diff_basis_snapshot"]
