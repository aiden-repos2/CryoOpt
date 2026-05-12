import json
from dataclasses import replace

import pytest
from tests.integration.test_catalog_resolution import _catalog_case

from cryoopt import AnalysisRun, analyze_project_bytes
from cryoopt.catalogs import CatalogRegistry, CatalogSnapshot
from cryoopt.contracts.cables import InlineCableRecord
from cryoopt.contracts.material_records import InlineMaterialRecord
from cryoopt.io.run_integrity import seal_analysis_run
from cryoopt.io.run_json import RunJsonError, analysis_run_json, load_analysis_run


def test_catalog_cable_retains_inline_material_equal_to_consumed_record(
    reference_bytes: bytes,
) -> None:
    data, registry = _catalog_case(reference_bytes)
    snapshot = registry.snapshots[0]
    material = next(
        entry.record
        for entry in snapshot.records
        if isinstance(entry.record, InlineMaterialRecord)
    )
    cable_entry = next(
        entry
        for entry in snapshot.records
        if isinstance(entry.record, InlineCableRecord)
    )
    cable = cable_entry.record
    assert isinstance(cable, InlineCableRecord)
    inline_constituent = cable.constituents[0].model_copy(update={"material": material})
    cable = cable.model_copy(update={"constituents": (inline_constituent,)})
    entries = tuple(
        replace(entry, record=cable) if entry is cable_entry else entry
        for entry in snapshot.records
    )
    registry = CatalogRegistry((CatalogSnapshot(snapshot.manifest, entries),))

    run = analyze_project_bytes(data, catalog_registry=registry)

    assert isinstance(run, AnalysisRun)
    assert load_analysis_run(analysis_run_json(run)) == run
    cable_pin = next(
        entry for entry in run.catalog_snapshot if entry.record_id == cable.record_id
    )
    assert cable_pin.record_snapshot is not None


def test_identical_materials_from_different_catalogs_round_trip(
    reference_bytes: bytes,
) -> None:
    data, registry = _catalog_case(reference_bytes)
    snapshot = registry.snapshots[0]
    material = next(
        entry
        for entry in snapshot.records
        if isinstance(entry.record, InlineMaterialRecord)
    )
    manifest = snapshot.manifest.model_copy(update={"catalog_id": "second-catalog"})
    registry = registry.register(CatalogSnapshot(manifest, (material,)))
    document = json.loads(data)
    document["catalog_manifests"].append(
        manifest.model_dump(mode="json", exclude_none=True)
    )
    source = document["scenarios"][0]["system"]["thermal_paths"][0]["material"]
    source["catalog_id"] = "second-catalog"

    run = analyze_project_bytes(
        json.dumps(document).encode(), catalog_registry=registry
    )

    assert isinstance(run, AnalysisRun)
    material_pins = [
        entry
        for entry in run.catalog_snapshot
        if entry.record_id == material.record.record_id
    ]
    assert len(material_pins) == 2
    assert material_pins[0].record_hash == material_pins[1].record_hash
    assert load_analysis_run(analysis_run_json(run)) == run


def test_legacy_catalog_runs_keep_scientific_fingerprints_and_round_trip(
    reference_bytes: bytes,
) -> None:
    data, registry = _catalog_case(reference_bytes)
    run = analyze_project_bytes(data, catalog_registry=registry)
    assert isinstance(run, AnalysisRun)
    legacy = seal_analysis_run(
        run.model_copy(
            update={
                "catalog_snapshot": tuple(
                    entry.model_copy(update={"record_snapshot": None})
                    for entry in run.catalog_snapshot
                ),
            }
        )
    )

    assert legacy.result_fingerprint == run.result_fingerprint
    assert legacy.checksum != run.checksum
    encoded = analysis_run_json(legacy)
    assert b'"record_snapshot"' not in encoded
    assert load_analysis_run(encoded) == legacy


def test_changed_original_catalog_payload_cannot_be_resealed_as_valid(
    reference_bytes: bytes,
) -> None:
    data, registry = _catalog_case(reference_bytes)
    run = analyze_project_bytes(data, catalog_registry=registry)
    assert isinstance(run, AnalysisRun)
    entry = run.catalog_snapshot[0]
    assert entry.record_snapshot is not None
    changed = dict(entry.record_snapshot)
    changed["subject"] = "Modified catalog payload"
    forged_entry = entry.model_copy(update={"record_snapshot": changed})
    forged = seal_analysis_run(
        run.model_copy(
            update={
                "catalog_snapshot": (forged_entry, *run.catalog_snapshot[1:]),
            }
        )
    )

    with pytest.raises(RunJsonError) as raised:
        analysis_run_json(forged)

    assert raised.value.code == "RUN_SCENARIO_SOURCE_MISMATCH"


@pytest.mark.parametrize("keep_some_snapshots", (False, True))
def test_legacy_or_mixed_catalog_runs_reject_unconsumed_records(
    reference_bytes: bytes,
    keep_some_snapshots: bool,
) -> None:
    data, registry = _catalog_case(reference_bytes)
    run = analyze_project_bytes(data, catalog_registry=registry)
    assert isinstance(run, AnalysisRun)
    entries = tuple(
        entry
        if keep_some_snapshots and index
        else entry.model_copy(update={"record_snapshot": None})
        for index, entry in enumerate(run.catalog_snapshot)
    )
    extra = entries[0].model_copy(
        update={"record_id": "zz-unused", "record_snapshot": None}
    )
    forged = seal_analysis_run(
        run.model_copy(
            update={
                "catalog_snapshot": (*entries, extra),
            }
        )
    )

    with pytest.raises(RunJsonError) as raised:
        analysis_run_json(forged)

    assert raised.value.code == "RUN_SCENARIO_SOURCE_MISMATCH"
