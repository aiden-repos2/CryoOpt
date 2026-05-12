import json
from dataclasses import replace
from typing import Any

import pytest
from pydantic import TypeAdapter
from tests.unit._typed_fixture import variant_document

from cryoopt.analysis.contribution_ids import contribution_id
from cryoopt.analysis.thermal_budget import evaluate_components
from cryoopt.contracts.identifiers import Identifier
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.status import ContributionStatus
from cryoopt.domain.paths import ConductiveSupport
from cryoopt.normalization.inputs import normalize_project_inputs


@pytest.mark.parametrize(
    ("parts", "expected"),
    [
        (("support-1", "conduction", None), "support-1-conduction"),
        (("payload", "fixed", None), "payload-fixed"),
        (("cable-1", "segment", "001"), "cable-1-segment-001"),
        (("drive", "electrical", "stage-4k"), "drive-electrical-stage-4k"),
    ],
)
def test_short_unambiguous_contribution_ids_keep_their_spelling(
    parts: tuple[str, str, str | None], expected: str
) -> None:
    assert contribution_id(*parts) == expected


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (("a", "electrical", "b-fixed"), ("a-electrical-b", "fixed", None)),
        (("a", "electrical", "b-conduction"), ("a-electrical-b", "conduction", None)),
        (("a", "electrical", "b-radiation"), ("a-electrical-b", "radiation", None)),
        (("a", "electrical", "b-segment-001"), ("a-electrical-b", "segment", "001")),
        (("a", "electrical", "electrical-b"), ("a-electrical", "electrical", "b")),
    ],
)
def test_ambiguous_combinations_have_distinct_stable_ids(
    first: tuple[str, str, str | None], second: tuple[str, str, str | None]
) -> None:
    first_id, second_id = contribution_id(*first), contribution_id(*second)
    assert first_id != second_id
    assert contribution_id(*first) == first_id
    assert contribution_id(*second) == second_id
    assert TypeAdapter(Identifier).validate_python(first_id) == first_id
    assert TypeAdapter(Identifier).validate_python(second_id) == second_id


def test_derived_hash_namespace_cannot_collide_with_a_readable_id() -> None:
    hashed = contribution_id("x" * 128, "fixed")
    assert contribution_id(hashed, "fixed") != hashed
    assert contribution_id("cryoopt-derived-owner", "fixed").startswith(
        "cryoopt-derived-"
    )
    assert contribution_id("cryoopt-derived-owner", "fixed") != (
        "cryoopt-derived-owner-fixed"
    )


def test_maximum_authored_ids_produce_valid_bounded_contribution_ids(
    reference_bytes: bytes,
) -> None:
    document = variant_document(reference_bytes)
    system = document["scenarios"][0]["system"]
    stage_id = "s" * 128
    _rename_stage(system, "stage-4k", stage_id)
    for index, path in enumerate(system["thermal_paths"]):
        path["path_id"] = str(index) + "p" * 127
    system["cable_assemblies"][0]["cable_id"] = "c" * 128
    for index, source in enumerate(system["heat_sources"]):
        source["source_id"] = str(index) + "h" * 127
    project = SystemProject.model_validate_json(json.dumps(document))
    scenario = normalize_project_inputs(project).scenarios[0]

    evaluated = evaluate_components(scenario)
    ids = tuple(item.contribution_id for item in evaluated.contributions)

    assert len(ids) == 8
    assert len(set(ids)) == len(ids)
    assert all(len(item) <= 128 for item in ids)
    assert all(
        item.status is ContributionStatus.VALID for item in evaluated.contributions
    )
    assert evaluate_components(scenario).contributions == evaluated.contributions

    broken_paths = tuple(
        replace(path, length_m=0.0) if isinstance(path, ConductiveSupport) else path
        for path in scenario.system.thermal_paths
    )
    broken = replace(
        scenario, system=replace(scenario.system, thermal_paths=broken_paths)
    )
    invalid = evaluate_components(broken)
    assert tuple(item.contribution_id for item in invalid.contributions) == ids
    assert any(
        item.status is ContributionStatus.INVALID for item in invalid.contributions
    )


def _rename_stage(system: dict[str, Any], previous: str, current: str) -> None:
    for node in system["nodes"]:
        if node["node_id"] == previous:
            node["node_id"] = current
    for path in system["thermal_paths"]:
        for endpoint in ("node_a", "node_b"):
            if path[endpoint] == previous:
                path[endpoint] = current
    for cable in system["cable_assemblies"]:
        for anchor in cable["anchors"]:
            if anchor["node_id"] == previous:
                anchor["node_id"] = current
    for source in system["heat_sources"]:
        if source.get("receiving_stage_id") == previous:
            source["receiving_stage_id"] = current
        for deposition in source.get("deposition", []):
            if deposition["stage_id"] == previous:
                deposition["stage_id"] = current
