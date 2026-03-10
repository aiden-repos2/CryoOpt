import json
from dataclasses import FrozenInstanceError

import pytest
from tests.unit._typed_fixture import variant_document

from cryoopt.contracts.project import SystemProject
from cryoopt.domain.curves import (
    ConstantCapacity,
    ConstantConductivity,
    TabulatedCapacity,
    TabulatedConductivity,
)
from cryoopt.domain.paths import ConductiveSupport, RadiationEnclosure
from cryoopt.domain.sources import (
    DcI2RSource,
    DcViSource,
    EmpiricalHeatSource,
    FixedHeatSource,
    MeasuredRealPowerSource,
)
from cryoopt.normalization.inputs import normalize_project_inputs


def _project(reference_bytes: bytes) -> SystemProject:
    return SystemProject.model_validate_json(reference_bytes)


def test_reference_scenario_maps_to_typed_si_inputs(reference_bytes: bytes) -> None:
    inputs = normalize_project_inputs(_project(reference_bytes))
    scenario = inputs.scenarios[0]
    ambient, stage = scenario.system.nodes
    support = scenario.system.thermal_paths[0]
    source = scenario.system.heat_sources[0]

    assert inputs.project_id == "first-slice"
    assert (ambient.node_id, ambient.temperature_k) == ("ambient", 300.0)
    assert (stage.node_id, stage.temperature_k) == ("stage-4k", 4.0)
    assert stage.capacity is not None
    assert isinstance(stage.capacity.record.curve, ConstantCapacity)
    assert stage.capacity.record.curve.capacity_w == 0.005
    assert isinstance(support, ConductiveSupport)
    assert isinstance(support.material.curve, ConstantConductivity)
    assert (support.length_m, support.area_m2) == (1.0, 0.0001)
    assert isinstance(source, FixedHeatSource)
    assert source.power_w == 0.00104


def test_typed_inputs_are_deeply_immutable(reference_bytes: bytes) -> None:
    inputs = normalize_project_inputs(_project(reference_bytes))
    with pytest.raises(FrozenInstanceError):
        inputs.scenarios[0].system.nodes[0].__setattr__("temperature_k", 20.0)
    with pytest.raises(FrozenInstanceError):
        inputs.scenarios[0].model_policy.__setattr__("model_versions", ())


def test_equivalent_authored_units_produce_equal_typed_inputs(
    reference_bytes: bytes,
) -> None:
    original = _project(reference_bytes)
    document = variant_document(reference_bytes, variants=False)
    path = document["scenarios"][0]["system"]["thermal_paths"][0]
    path["length"] = {"value": 100.0, "unit": "cm"}
    path["area"] = {"value": 1.0, "unit": "cm^2"}
    source = document["scenarios"][0]["system"]["heat_sources"][0]
    source["power"] = {"value": 1.04, "unit": "mW"}

    assert normalize_project_inputs(original) == normalize_project_inputs(
        SystemProject.model_validate_json(json.dumps(document))
    )


def test_conductive_endpoints_map_canonically(reference_bytes: bytes) -> None:
    original = _project(reference_bytes)
    document = variant_document(reference_bytes, variants=False)
    path = document["scenarios"][0]["system"]["thermal_paths"][0]
    path["node_a"], path["node_b"] = path["node_b"], path["node_a"]

    assert normalize_project_inputs(original) == normalize_project_inputs(
        SystemProject.model_validate_json(json.dumps(document))
    )


def test_representative_variants_map_without_pydantic_leakage(
    reference_bytes: bytes,
) -> None:
    document = variant_document(reference_bytes)
    scenario = normalize_project_inputs(
        SystemProject.model_validate_json(json.dumps(document))
    ).scenarios[0]

    capacity = scenario.system.nodes[1].capacity
    assert capacity is not None
    assert isinstance(capacity.record.curve, TabulatedCapacity)
    support = next(
        path
        for path in scenario.system.thermal_paths
        if isinstance(path, ConductiveSupport)
    )
    radiation = next(
        path
        for path in scenario.system.thermal_paths
        if isinstance(path, RadiationEnclosure)
    )
    assert isinstance(support, ConductiveSupport)
    assert isinstance(support.material.curve, TabulatedConductivity)
    assert isinstance(radiation, RadiationEnclosure)
    assert radiation.surface_a.surface_id == "shield-outer"
    assert radiation.surface_a.area_m2 == 0.01
    cable = scenario.system.cable_assemblies[0]
    assert cable.construction.constituents[0].density_kg_m3 == pytest.approx(8000.0)
    assert cable.electrical_metric is not None
    assert cable.electrical_metric.frequency_hz == 5.0e9
    assert cable.rf_trade_case is not None
    assert cable.rf_trade_case.input_power_w == 0.001
    source_types = {type(source) for source in scenario.system.heat_sources}
    assert source_types == {
        DcI2RSource,
        DcViSource,
        EmpiricalHeatSource,
        FixedHeatSource,
        MeasuredRealPowerSource,
    }
