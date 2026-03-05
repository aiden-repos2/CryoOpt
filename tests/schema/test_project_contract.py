import json
from collections.abc import Callable
from typing import Any

import pytest

from cryoopt.application.validate_project import validate_project_bytes
from cryoopt.contracts.validation import ValidationReport, ValidationStatus

Project = dict[str, Any]
ProjectMutation = Callable[[Project], None]


def _report_after(
    reference_bytes: bytes, mutation: ProjectMutation
) -> ValidationReport:
    project = json.loads(reference_bytes)
    mutation(project)
    return validate_project_bytes(json.dumps(project).encode())


def _scenario(project: Project) -> Project:
    scenarios = project["scenarios"]
    assert isinstance(scenarios, list)
    scenario = scenarios[0]
    assert isinstance(scenario, dict)
    return scenario


def _system(project: Project) -> Project:
    system = _scenario(project)["system"]
    assert isinstance(system, dict)
    return system


@pytest.mark.parametrize(
    "mutation",
    [
        lambda project: project["model_policy"]["model_versions"].pop(
            "SM-CND-001"
        ),
        lambda project: project["model_policy"]["model_versions"].update(
            {"SM-CND-001": "2.0.0"}
        ),
        lambda project: _scenario(project)["analysis_settings"][
            "stage_reserve_overrides"
        ].update({"missing-stage": 0.2}),
    ],
)
def test_cross_contract_policy_errors_are_rejected(
    reference_bytes: bytes, mutation: ProjectMutation
) -> None:
    report = _report_after(reference_bytes, mutation)
    assert report.status is ValidationStatus.INVALID


def test_undeclared_catalog_reference_is_rejected(reference_bytes: bytes) -> None:
    def mutate(project: Project) -> None:
        path = _system(project)["thermal_paths"][0]
        path["material"] = {
            "source_kind": "catalog",
            "catalog_id": "missing-catalog",
            "record_id": "material-1",
            "record_version": "1.0.0",
        }

    report = _report_after(reference_bytes, mutate)
    assert report.status is ValidationStatus.INVALID
    assert "undeclared catalogs" in report.diagnostics[0].message


def test_declared_but_unresolved_catalog_fails_closed(reference_bytes: bytes) -> None:
    def mutate(project: Project) -> None:
        path = _system(project)["thermal_paths"][0]
        path["material"] = {
            "source_kind": "catalog",
            "catalog_id": "materials",
            "record_id": "material-1",
            "record_version": "1.0.0",
        }
        project["catalog_manifests"] = [
            {
                "catalog_id": "materials",
                "catalog_version": "1.0.0",
                "content_hash": "sha256:" + "0" * 64,
                "source_kind": "bundled",
                "expected_evidence_status": "not_assessed",
                "expected_licensing_status": "metadata_only",
            }
        ]

    report = _report_after(reference_bytes, mutate)
    assert report.status is ValidationStatus.RESOURCE_ERROR
    assert report.diagnostics[0].code == "CATALOG_RESOLUTION_UNAVAILABLE"
    assert report.project_id == "first-slice"
    assert report.project_schema_version == 1
    assert report.source_project_snapshot is None


def test_unused_catalog_manifest_is_rejected(reference_bytes: bytes) -> None:
    def mutate(project: Project) -> None:
        project["catalog_manifests"] = [
            {
                "catalog_id": "unused",
                "catalog_version": "1.0.0",
                "content_hash": "sha256:" + "0" * 64,
                "source_kind": "bundled",
                "expected_evidence_status": "not_assessed",
                "expected_licensing_status": "metadata_only",
            }
        ]

    report = _report_after(reference_bytes, mutate)
    assert report.status is ValidationStatus.INVALID
    assert "must be referenced" in report.diagnostics[0].message


def test_component_model_ids_are_registered_contracts(reference_bytes: bytes) -> None:
    def mutate(project: Project) -> None:
        _system(project)["thermal_paths"][0]["model_id"] = "SM-XYZ-999"

    report = _report_after(reference_bytes, mutate)
    assert report.status is ValidationStatus.INVALID


@pytest.mark.parametrize("condition_set", ["material", "capacity"])
def test_inline_records_require_applicability_conditions(
    reference_bytes: bytes, condition_set: str
) -> None:
    def mutate(project: Project) -> None:
        if condition_set == "material":
            _system(project)["thermal_paths"][0]["material"][
                "source_conditions"
            ] = []
        else:
            _system(project)["nodes"][1]["capacity"]["record"][
                "held_constant_conditions"
            ] = []

    report = _report_after(reference_bytes, mutate)
    assert report.status is ValidationStatus.INVALID


@pytest.mark.parametrize("target", ["capacity", "material"])
def test_inline_data_domains_are_enforced(
    reference_bytes: bytes, target: str
) -> None:
    def mutate(project: Project) -> None:
        if target == "capacity":
            nodes = _system(project)["nodes"]
            domain = nodes[1]["capacity"]["record"]["capacity_model"][
                "temperature_domain"
            ]
            domain["maximum"] = {"value": 3.9, "unit": "K"}
        else:
            paths = _system(project)["thermal_paths"]
            domain = paths[0]["material"]["conductivity_model"][
                "temperature_domain"
            ]
            domain["maximum"] = {"value": 299.0, "unit": "K"}

    report = _report_after(reference_bytes, mutate)
    assert report.status is ValidationStatus.INVALID
