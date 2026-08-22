"""Collect model settings for a scenario that failed validation."""

from cryoopt.analysis.diff_models import (
    CatalogManifestBasis,
    DiffBasis,
    EngineBasis,
)
from cryoopt.application.project_source import ParsedProject
from cryoopt.application.run_context import RunContext
from cryoopt.version import (
    PROJECT_FINGERPRINT_POLICY,
    PROJECT_FINGERPRINT_POLICY_V2,
    __version__,
)


def project_diff_basis(
    parsed: ParsedProject,
    context: RunContext,
) -> DiffBasis:
    project = parsed.source_project
    policy = project.model_policy
    return DiffBasis(
        project_id=project.project_id,
        source_checksum=parsed.source_checksum,
        project_fingerprint=parsed.project_fingerprint,
        fingerprint_policy=(
            PROJECT_FINGERPRINT_POLICY_V2
            if int(project.schema_version) == 2
            else PROJECT_FINGERPRINT_POLICY
        ),
        engine=EngineBasis(package_version=__version__, build_id=context.build_id),
        model_versions=tuple(policy.model_versions.items()),
        catalog_manifests=tuple(
            CatalogManifestBasis(
                catalog_id=item.catalog_id,
                catalog_version=item.catalog_version,
                manifest_hash=item.content_hash,
            )
            for item in project.catalog_manifests
        ),
        numerical_policy_id=policy.numerical_policy.policy_id,
        numerical_policy_version=policy.numerical_policy.version,
        physical_constants_version=policy.physical_constants_version,
    )


__all__ = ["project_diff_basis"]
