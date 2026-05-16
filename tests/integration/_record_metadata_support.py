"""Synthetic annotated records shared by project and catalog workflow checks."""

from copy import deepcopy
from typing import Any

from tests.unit._typed_fixture import variant_document

from cryoopt.contracts.run import AnalysisRun


def record_documents(system: dict[str, Any]) -> tuple[tuple[str, dict[str, Any]], ...]:
    cable = system["cable_assemblies"][0]["construction"]
    return (
        ("capacity", system["nodes"][1]["capacity"]["record"]),
        ("material", system["thermal_paths"][0]["material"]),
        ("radiation", system["thermal_paths"][1]["evidence"]),
        ("cable", cable),
        ("material", cable["constituents"][0]["material"]),
    )


def metadata_document(reference_bytes: bytes, *, annotated: bool) -> dict[str, Any]:
    document = variant_document(reference_bytes)
    system = document["scenarios"][0]["system"]
    constituent = system["cable_assemblies"][0]["construction"]["constituents"][0]
    constituent["material"] = deepcopy(constituent["material"])
    constituent["material"]["record_id"] = "custom-cable-material"
    if annotated:
        for _, record in record_documents(system):
            record["provenance"] = provenance_payload(record["record_id"])
    return document


def provenance_payload(record_id: str) -> dict[str, Any]:
    return {
        "citations": [
            {
                "citation": "Synthetic fixture, not a published measurement.",
                "source_type": "unknown",
                "title": "Synthetic source record",
                "authors": ["Fixture author"],
                "organization": "Example laboratory",
                "publisher": "Example publisher",
                "persistent_id": "fixture:source-v1",
                "url": "https://example.invalid/source",
                "retrieved_date": "2026-09-06",
                "locator": "Synthetic table 1, row 2",
            }
        ],
        "license": {
            "identifier": "LicenseRef-SyntheticFixture",
            "url": "https://example.invalid/permissions",
            "copyright_holder": "Fixture author",
            "attribution": "Synthetic data only",
            "conditions": "No third-party source is copied.",
            "note": "Metadata example, not a grant of rights.",
            "redistribution": "unknown",
        },
        "uncertainties": [
            {
                "property_name": "synthetic source property",
                "kind": "expanded",
                "value": {"value": 5.0, "unit": "percent"},
                "relative": True,
                "coverage_factor": 2.0,
                "confidence_level": 0.95,
                "distribution": "Synthetic normal-distribution assumption",
                "component": "unknown",
                "correlation_group": "fixture-calibration",
                "source_type": "unknown",
                "note": "Not a measured uncertainty or propagated output.",
            },
            {
                "property_name": "synthetic temperature interval",
                "kind": "interval",
                "lower_bound": {"value": 4.0, "unit": "K"},
                "upper_bound": {"value": 5000.0, "unit": "mK"},
                "note": "Source bounds, not an operating validity domain.",
            },
            {"property_name": "unreported source property", "kind": "unknown"},
        ],
        "reviews": [
            {
                "review_id": "fixture-review",
                "checklist_version": "1.0.0",
                "decision": "approved",
                "reviewer": "Synthetic reviewer",
                "review_date": "2026-09-06",
                "artifact_hash": "sha256:" + "1" * 64,
            }
        ],
        "note": f"User metadata for {record_id}; no evidence promotion.",
    }


def nominal_values(run: AnalysisRun) -> tuple[object, ...]:
    return (
        tuple(
            (
                item.contribution_id,
                item.heat_current_w,
                item.ledger_entries,
                item.status,
            )
            for item in run.contributions
        ),
        tuple(
            (
                item.stage_id,
                item.signed_balance_w,
                item.capacity_w,
                item.margin_w,
                item.calculation_status,
            )
            for item in run.stage_balances
        ),
        tuple((item.cable_id, item.trade) for item in run.cable_results),
        run.status,
        tuple(item.evidence_status for item in run.contributions),
    )
