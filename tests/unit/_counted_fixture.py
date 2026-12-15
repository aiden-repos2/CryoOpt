"""Synthetic counted-load inputs shared by focused workflow tests."""

import json
from typing import Any


def source_document() -> dict[str, Any]:
    return {
        "kind": "counted_empirical",
        "source_id": "measured-wires",
        "receiving_stage_id": "stage-4k",
        "power_per_line": {"value": 2.5, "unit": "uW"},
        "count": 24,
        "category": "wiring",
        "origin_kind": "measured",
        "source_note": "Synthetic measurement record.",
        "validity_conditions": ["Identical lines at the stated test conditions."],
    }


def project_document(reference_bytes: bytes, *, version: int = 1) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(reference_bytes)
    document["schema_version"] = version
    document["scenarios"][0]["system"]["heat_sources"] = [source_document()]
    versions = document["model_policy"]["model_versions"]
    del versions["SM-FIX-001"]
    versions["SM-CNT-001"] = "1.0.0"
    return document
