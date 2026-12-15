"""Predeclared five-stage task with known heat and incomplete cost inputs."""

import json
from copy import deepcopy
from typing import Any

import pytest

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.application.compare_project import compare_project_execution_bytes
from cryoopt.application.diff_execution import DiffExecution
from cryoopt.constants import PHYSICAL_CONSTANTS_VERSION_V2
from cryoopt.contracts.diff_v2 import ScenarioDiffV2
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.contracts.status import FeasibilityStatus
from cryoopt.io.diff_json import (
    load_scenario_diff,
    scenario_diff_json,
)


def researcher_inputs(reference_bytes: bytes) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(reference_bytes)
    document["schema_version"] = 2
    document["project_id"] = "researcher-wiring-followup"
    document["metadata"]["title"] = "Fictional five-stage wiring choice"
    document["metadata"]["description"] = "Proxy task; no real hardware measurements."
    policy = document["model_policy"]
    policy["physical_constants_version"] = PHYSICAL_CONSTANTS_VERSION_V2
    policy["model_versions"].pop("SM-CND-001")
    policy["model_versions"].update({"SM-CNT-001": "1.0.0", "SM-CST-001": "1.0.0"})
    scenario = document["scenarios"][0]
    template = scenario["system"]["nodes"][1]
    boundary = deepcopy(scenario["system"]["nodes"][0])
    nodes = [boundary]
    loads: list[dict[str, Any]] = []
    for identifier, temperature, load, capacity_w in (
        ("50k", 50.0, 20.0, 40.0),
        ("4k", 4.0, 0.5, 1.0),
        ("still", 0.8, 0.004, 0.01),
        ("cold-plate", 0.1, 0.00005, 0.0002),
        ("mxc", 0.02, 0.00000058, 0.0000035),
    ):
        node = deepcopy(template)
        node.update(
            node_id=identifier,
            name=identifier,
            temperature={"value": temperature, "unit": "K"},
        )
        capacity = node["capacity"]
        capacity["operating_configuration_id"] = "lab-wiring"
        record = capacity["record"]
        record.update(
            record_id=f"capacity-{identifier}", baseline_configuration_id="lab-wiring"
        )
        record["origin_note"] = "Fictional supplied total heat lift for proxy task."
        record["capacity_model"] = {
            "model_kind": "constant",
            "capacity": {"value": capacity_w, "unit": "W"},
            "temperature_domain": {
                "minimum": {"value": temperature * 0.99, "unit": "K"},
                "maximum": {"value": temperature * 1.01, "unit": "K"},
            },
        }
        nodes.append(node)
        loads.append(
            {
                "kind": "fixed",
                "source_id": f"budget-{identifier}",
                "receiving_stage_id": identifier,
                "power": {"value": load, "unit": "W"},
                "category": "payload",
                "origin_kind": "engineering_assumption",
                "source_note": (
                    "Fictional prescribed stage budget; no duplicate wiring model."
                ),
            }
        )
    for identifier, count, power in (("microwave", 8, 0.3), ("dc", 24, 0.01)):
        loads.append(
            {
                "kind": "counted_empirical",
                "source_id": identifier,
                "receiving_stage_id": "mxc",
                "power_per_line": {"value": power, "unit": "uW"},
                "count": count,
                "category": "wiring",
                "origin_kind": "engineering_assumption",
                "source_note": (
                    "Fictional empirical planning input for this prescribed state."
                ),
                "validity_conditions": [
                    "0.02 K stage; eight microwave and 24 DC lines"
                ],
            }
        )
    scenario.update(
        scenario_id="wiring-a",
        name="Wiring A",
        installation_id="lab",
        operating_configuration_id="lab-wiring",
        operating_state_id="nominal",
    )
    scenario["system"] = {
        "nodes": nodes,
        "thermal_paths": [],
        "cable_assemblies": [],
        "heat_sources": loads,
    }
    scenario["analysis_settings"] = {
        "reserve_threshold": 0.25,
        "stage_reserve_overrides": {},
    }
    scenario["operating_case"] = {
        "case_id": "nominal",
        "workload_id": "eight-rf-24-dc",
        "kind": "nominal",
        "required_for_design": True,
        "required_stage_ids": [node["node_id"] for node in nodes[1:]],
        "required_study_constraints": ["reserve"],
    }
    scenario["study"] = {
        "cost": {
            "currency": "USD",
            "price_year": 2026,
            "horizon_years": 5,
            "line_items": [
                {
                    "item_id": "hardware",
                    "category": "capital",
                    "amount": 20000.0,
                    "description": "Supplied hardware quote",
                    "source_kind": "engineering_assumption",
                    "source_note": "Fictional USD 2026 quote",
                }
            ],
        }
    }
    scenario["assumption_notes"] = [
        "Functional line counts established outside this thermal task; "
        "no electrical prediction."
    ]
    candidate = deepcopy(scenario)
    candidate.update(scenario_id="wiring-b", name="Wiring B")
    candidate["system"]["heat_sources"][-2]["power_per_line"]["value"] = 0.125
    candidate["study"]["cost"]["line_items"][0]["amount"] = 21600.0
    document["scenarios"] = [scenario, candidate]
    return document


def test_predeclared_five_stage_task(reference_bytes: bytes) -> None:
    data = json.dumps(researcher_inputs(reference_bytes)).encode()
    for identifier, heat, reserve, passed in (
        ("wiring-a", 3.22e-6, 0.08, False),
        ("wiring-b", 1.82e-6, 0.48, True),
    ):
        run = analyze_project_bytes(data, scenario_id=identifier)
        assert isinstance(run, AnalysisRunV2)
        balance = next(item for item in run.stage_balances if item.stage_id == "mxc")
        assert balance.cooling_required_w == pytest.approx(heat)
        assert balance.reserve_fraction == pytest.approx(reserve)
        assert balance.feasibility_status is FeasibilityStatus.FEASIBLE
        assert run.study_results.operating_case is not None
        assert run.study_results.cost is not None
        assert run.study_results.operating_case.overall_requirements_met is passed
        assert run.study_results.cost.ownership_total is None
    execution = compare_project_execution_bytes(data, baseline_scenario_id="wiring-a")
    assert isinstance(execution, DiffExecution)
    assert isinstance(execution.diff, ScenarioDiffV2)
    cost = execution.diff.costs[1]
    assert cost.capital_status == "comparable" and cost.capital_delta == 1600.0
    assert cost.ownership_delta is None
    assert load_scenario_diff(scenario_diff_json(execution.diff)) == execution.diff
