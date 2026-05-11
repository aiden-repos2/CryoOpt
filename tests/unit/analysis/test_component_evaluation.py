import json
import math
from dataclasses import replace
from typing import Any

import pytest
from tests.unit._typed_fixture import variant_document

from cryoopt.analysis.cable_paths import evaluate_cable_paths
from cryoopt.analysis.thermal_budget import evaluate_components
from cryoopt.contracts.capacity import AccountingClass
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import ApplicabilityStatus, ContributionStatus
from cryoopt.domain.system import ScenarioInputs
from cryoopt.normalization.inputs import normalize_project_inputs


def _scenario(document: bytes | dict[str, Any]) -> ScenarioInputs:
    payload = document if isinstance(document, bytes) else json.dumps(document)
    project = SystemProject.model_validate_json(payload)
    return normalize_project_inputs(project).scenarios[0]


def test_first_slice_emits_typed_contributions_and_capacity(
    reference_bytes: bytes,
) -> None:
    result = evaluate_components(_scenario(reference_bytes))

    assert tuple(item.contribution_id for item in result.contributions) == (
        "payload-fixed-1-fixed",
        "support-1-conduction",
    )
    fixed, support = result.contributions
    assert fixed.heat_current_w == pytest.approx(0.00104)
    assert support.heat_current_w == pytest.approx(0.00296)
    ledger_values = tuple(item.signed_heat_w for item in support.ledger_entries)
    assert ledger_values == pytest.approx((-0.00296, 0.00296))
    assert support.data_references[0].content_hash.startswith("sha256:")
    assert result.capacities[0].capacity_w == pytest.approx(0.005)
    assert result.capacities[0].data_reference.content_hash.startswith("sha256:")
    assert all(
        item.evidence_status is EvidenceStatus.NOT_ASSESSED
        for item in result.contributions
    )
    assert result.diagnostics == ()


def test_custom_cable_and_all_component_models_share_one_evaluation_path(
    reference_bytes: bytes,
) -> None:
    result = evaluate_components(_scenario(variant_document(reference_bytes)))

    contribution_ids = {item.contribution_id for item in result.contributions}
    assert {
        "cable-1-segment-001",
        "radiation-1-radiation",
        "i2r-1-electrical-stage-4k",
        "vi-1-electrical-stage-4k",
        "measured-1-electrical-stage-4k",
    } <= contribution_ids
    cable = result.cables[0].result
    assert cable is not None
    assert cable.mass_kg == pytest.approx(0.00016)
    assert cable.delay_s == pytest.approx(5.0e-9)
    assert cable.attenuation_db == pytest.approx(0.3)
    assert cable.rf_power is not None
    assert result.diagnostics == ()


def test_incremental_capacity_classification_reaches_each_contribution(
    reference_bytes: bytes,
) -> None:
    document = json.loads(reference_bytes)
    capacity = document["scenarios"][0]["system"]["nodes"][1]["capacity"]
    capacity["record"]["capacity_basis"] = "incremental_external_load"
    capacity["contribution_accounting"] = {
        "payload-fixed-1": "incremental_external",
        "support-1": "included_in_source_baseline",
    }

    result = evaluate_components(_scenario(document))
    accounting = {
        item.owner_id: item.capacity_accounting[0].accounting_class
        for item in result.contributions
    }
    assert accounting == {
        "payload-fixed-1": AccountingClass.INCREMENTAL_EXTERNAL,
        "support-1": AccountingClass.INCLUDED_IN_SOURCE_BASELINE,
    }
    assert all(item.status is ContributionStatus.VALID for item in result.contributions)


def test_capacity_configuration_mismatch_is_labeled_screening_only(
    reference_bytes: bytes,
) -> None:
    document = json.loads(reference_bytes)
    capacity = document["scenarios"][0]["system"]["nodes"][1]["capacity"]
    capacity["operating_configuration_id"] = "alternate-test-configuration"

    result = evaluate_components(_scenario(document))

    evaluated = result.capacities[0]
    assert evaluated.capacity_w == pytest.approx(0.005)
    assert evaluated.applicability_status is ApplicabilityStatus.SCREENING_ONLY
    assert evaluated.diagnostic_codes == ("CAPACITY_SCREENING_ONLY",)
    assert result.diagnostics[0].context == {
        "operating_configuration_id": "alternate-test-configuration",
        "baseline_configuration_id": "synthetic-total-lift-v1",
    }


def test_capacity_numeric_failure_preserves_valid_contributions(
    reference_bytes: bytes,
) -> None:
    document = json.loads(reference_bytes)
    record = document["scenarios"][0]["system"]["nodes"][1]["capacity"]["record"]
    record["capacity_model"] = {
        "model_kind": "pchip_table",
        "knots": [
            {"temperature": {"value": temperature, "unit": "K"},
             "capacity": {"value": capacity, "unit": "W"}}
            for temperature, capacity in ((3.0, 1.0e308), (4.0, 0.0), (5.0, 1.0e308))
        ],
    }

    result = evaluate_components(_scenario(document))

    assert all(item.status is ContributionStatus.VALID for item in result.contributions)
    assert result.capacities[0].capacity_w is None
    assert result.capacities[0].diagnostic_codes == ("CAP_RESULT_INVALID",)
    assert result.diagnostics[0].code == "CAP_RESULT_INVALID"


def test_cable_kernel_failure_becomes_typed_invalid_contributions(
    reference_bytes: bytes,
) -> None:
    scenario = _scenario(variant_document(reference_bytes))
    nodes = {node.node_id: node for node in scenario.system.nodes}
    cable = replace(scenario.system.cable_assemblies[0], count=0)

    contributions, evaluated, diagnostics = evaluate_cable_paths(cable, nodes)

    assert evaluated.result is None
    assert all(item.status is ContributionStatus.INVALID for item in contributions)
    assert all(
        item.diagnostic_codes == ("CBL_COUNT_INVALID",) for item in contributions
    )
    assert diagnostics[0].code == "CBL_COUNT_INVALID"


def test_multi_intercept_cable_emits_conserved_adjacent_ledgers(
    reference_bytes: bytes,
) -> None:
    document = variant_document(reference_bytes)
    system = document["scenarios"][0]["system"]
    system["nodes"].insert(
        1,
        {
            "node_id": "stage-50k",
            "name": "Synthetic 50 K intercept",
            "role": "refrigerated_stage",
            "temperature": {"value": 50.0, "unit": "K"},
        },
    )
    system["cable_assemblies"][0]["anchors"].insert(
        1,
        {
            "node_id": "stage-50k",
            "path_position": {"value": 0.5, "unit": "m"},
        },
    )
    scenario = _scenario(document)
    nodes = {node.node_id: node for node in scenario.system.nodes}

    contributions, _, diagnostics = evaluate_cable_paths(
        scenario.system.cable_assemblies[0], nodes
    )

    assert tuple(item.endpoint_node_ids for item in contributions) == (
        ("ambient", "stage-50k"),
        ("stage-50k", "stage-4k"),
    )
    assert all(
        math.fsum(entry.signed_heat_w for entry in item.ledger_entries) == 0.0
        for item in contributions
    )
    assert diagnostics == ()


def test_reversed_authored_support_endpoints_keep_hot_to_cold_ledger(
    reference_bytes: bytes,
) -> None:
    original = variant_document(reference_bytes, variants=False)
    reversed_document = variant_document(reference_bytes, variants=False)
    path = reversed_document["scenarios"][0]["system"]["thermal_paths"][0]
    path["node_a"], path["node_b"] = path["node_b"], path["node_a"]

    expected = next(
        item
        for item in evaluate_components(_scenario(original)).contributions
        if item.owner_id == "support-1"
    )
    actual = next(
        item
        for item in evaluate_components(_scenario(reversed_document)).contributions
        if item.owner_id == "support-1"
    )

    assert actual.endpoint_node_ids == ("ambient", "stage-4k")
    assert actual.heat_current_w == expected.heat_current_w
    assert actual.ledger_entries == expected.ledger_entries


def test_swapped_radiation_surfaces_keep_hot_to_cold_ledger(
    reference_bytes: bytes,
) -> None:
    original = variant_document(reference_bytes)
    swapped_document = variant_document(reference_bytes)
    path = swapped_document["scenarios"][0]["system"]["thermal_paths"][1]
    path["node_a"], path["node_b"] = path["node_b"], path["node_a"]
    path["surface_a"], path["surface_b"] = path["surface_b"], path["surface_a"]
    path["view_factor_a_to_b"] = 0.25

    expected = next(
        item
        for item in evaluate_components(_scenario(original)).contributions
        if item.owner_id == "radiation-1"
    )
    actual = next(
        item
        for item in evaluate_components(_scenario(swapped_document)).contributions
        if item.owner_id == "radiation-1"
    )

    assert actual.endpoint_node_ids == ("ambient", "stage-4k")
    assert actual.heat_current_w == pytest.approx(expected.heat_current_w)
    assert tuple(entry.node_id for entry in actual.ledger_entries) == tuple(
        entry.node_id for entry in expected.ledger_entries
    )
    actual_ledger = tuple(
        entry.signed_heat_w for entry in actual.ledger_entries
    )
    expected_ledger = tuple(
        entry.signed_heat_w for entry in expected.ledger_entries
    )
    assert actual_ledger == pytest.approx(expected_ledger)
