import json
from copy import deepcopy

from tests.integration.test_catalog_resolution import _catalog_case

from cryoopt import (
    AnalysisRun,
    ScenarioDiff,
    analyze_project_bytes,
    compare_project_bytes,
    validate_project_bytes,
)
from cryoopt.catalogs import CatalogSnapshot
from cryoopt.contracts.validation import ValidationStatus


def test_whole_project_rejects_unused_manifest_after_catalog_expansion(
    reference_bytes: bytes,
) -> None:
    data, registry = _catalog_case(reference_bytes)
    snapshot = registry.snapshots[0]
    unused = snapshot.manifest.model_copy(update={"catalog_id": "unused-catalog"})
    registry = registry.register(CatalogSnapshot(unused, snapshot.records))
    document = json.loads(data)
    document["catalog_manifests"].append(
        unused.model_dump(mode="json", exclude_none=True)
    )
    other = deepcopy(document["scenarios"][0])
    other["scenario_id"] = "other"
    document["scenarios"].append(other)
    encoded = json.dumps(document).encode()

    validation = validate_project_bytes(encoded, catalog_registry=registry)

    assert validation.status is ValidationStatus.RESOURCE_ERROR
    assert validation.diagnostics[0].code == "CAT_MANIFEST_UNUSED"
    assert validation.diagnostics[0].context["catalog_id"] == "unused-catalog"
    assert validation.diagnostics[0].path == "/catalog_manifests/1"
    assert isinstance(
        analyze_project_bytes(
            encoded, scenario_id="baseline", catalog_registry=registry
        ),
        AnalysisRun,
    )
    assert isinstance(
        compare_project_bytes(
            encoded,
            baseline_scenario_id="baseline",
            catalog_registry=registry,
        ),
        ScenarioDiff,
    )
