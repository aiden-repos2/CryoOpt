"""Published optimization schemas expose the bounded contract, not free-form knobs."""

import json
from typing import Any

from tests.conftest import ROOT

from cryoopt.contracts.optimization_problem import MAX_OPTIMIZATION_CANDIDATES


def _schema(kind: str) -> dict[str, Any]:
    path = ROOT / f"schemas/optimization/{kind}/v1.schema.json"
    schema: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return schema


def test_problem_schema_has_only_typed_finite_decisions_and_metrics() -> None:
    schema = _schema("problem")
    properties = schema["properties"]
    assert properties["schema_version"]["const"] == 1
    assert properties["candidate_cap"]["maximum"] == MAX_OPTIMIZATION_CANDIDATES
    assert properties["mode"]["enum"] == ["generated_cable", "authored"]
    assert properties["objectives"]["maxItems"] == 3
    assert properties["intended_use"]["const"] == "experimental"
    assert schema["additionalProperties"] is False
    assert {
        "source_project",
        "generated_cable",
        "authored_designs",
        "required_cases",
        "objectives",
        "constraints",
    } <= set(properties)
    assert schema["$defs"]["ConstructionOption"]["properties"]["catalog_manifest"]
    assert (
        "redesigned_equilibrium_temperature_k"
        not in schema["$defs"]["MetricTarget"]["properties"]["metric_id"]["enum"]
    )


def test_result_schema_requires_audit_links_and_seal_fields() -> None:
    schema = _schema("result")
    candidate = schema["$defs"]["CandidateResult"]["properties"]
    run = schema["$defs"]["CaseRunReference"]["properties"]
    assert schema["properties"]["schema_version"]["const"] == 1
    assert schema["additionalProperties"] is False
    assert {"result_fingerprint", "artifact_hash", "problem_fingerprint"} <= set(
        schema["required"]
    )
    assert {"assignment", "objectives", "constraints", "case_runs"} <= set(candidate)
    assert {"run_artifact_hash", "run_result_fingerprint", "case_id"} <= set(run)
    assert schema["properties"]["completion_status"]["enum"] == [
        "complete",
        "complete_unverified",
        "cancelled",
    ]


def test_export_schema_identifies_optimization_without_fake_project_identity() -> None:
    schema = _schema("export")
    properties = schema["properties"]
    assert properties["export_schema_version"]["const"] == 1
    assert properties["artifact_type"]["const"] == "optimization_study"
    assert {
        "problem_fingerprint",
        "result_artifact_hash",
        "result_fingerprint",
        "files",
    } <= set(schema["required"])
    assert "project_id" not in properties
    assert schema["additionalProperties"] is False
    assert properties["completion_status"]["enum"] == [
        "complete",
        "complete_unverified",
        "cancelled",
    ]
