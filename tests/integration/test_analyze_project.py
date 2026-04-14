import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest
from tests.unit._typed_fixture import variant_document

from cryoopt.application.analyze_project import (
    ScenarioSelectionError,
    analyze_project_bytes,
    analyze_project_file,
)
from cryoopt.application.run_context import RunContext
from cryoopt.contracts.run import AnalysisRun, RunEnvironment
from cryoopt.contracts.validation import ValidationReport, ValidationStatus
from cryoopt.io.run_integrity import identities_match

ROOT = Path(__file__).parents[2]
GLD_009 = ROOT / "examples/golden/gld_009/project.json"


def _context(*, alternate: bool = False) -> RunContext:
    created = datetime(2026, 8, 4, 12, 0, tzinfo=UTC)
    return RunContext(
        run_id="run-alternate" if alternate else "run-reference",
        created_at_utc=created + (timedelta(seconds=1) if alternate else timedelta()),
        build_id="build-b" if alternate else "build-a",
        environment=RunEnvironment(
            python_version="3.12.0",
            platform="alternate" if alternate else "reference",
            dependencies=("pint==0.24", "pydantic==2.10", "scipy==1.15"),
            locale="en_US",
        ),
    )


def _run(value: AnalysisRun | ValidationReport) -> AnalysisRun:
    assert isinstance(value, AnalysisRun)
    return value


def test_single_scenario_project_builds_an_admissible_run(
    reference_bytes: bytes,
) -> None:
    run = _run(analyze_project_bytes(reference_bytes, context=_context()))

    assert run.input.scenario_id == "baseline"
    assert run.input.project_fingerprint
    assert run.input.input_fingerprint
    assert run.input.normalized_snapshot
    assert run.stage_balances
    assert run.system_balance.stage_ids == tuple(
        item.stage_id for item in run.stage_balances
    )
    assert identities_match(run)


def test_invalid_project_returns_report_instead_of_a_fabricated_run() -> None:
    outcome = analyze_project_bytes(b"{}", context=_context())

    assert isinstance(outcome, ValidationReport)
    assert outcome.status is ValidationStatus.INVALID


def test_multi_scenario_project_requires_an_explicit_selection(
    reference_bytes: bytes,
) -> None:
    document = cast(dict[str, Any], json.loads(reference_bytes))
    scenarios = cast(list[dict[str, Any]], document["scenarios"])
    alternate = deepcopy(scenarios[0])
    alternate["scenario_id"] = "alternate"
    alternate["name"] = "Alternate"
    scenarios.append(alternate)
    data = json.dumps(document).encode()

    with pytest.raises(ScenarioSelectionError, match="required"):
        analyze_project_bytes(data, context=_context())

    run = _run(analyze_project_bytes(data, scenario_id="alternate", context=_context()))
    assert run.input.scenario_id == "alternate"


def test_explicit_analysis_isolates_unrelated_catalog_failure(
    reference_bytes: bytes,
) -> None:
    document = cast(dict[str, Any], json.loads(reference_bytes))
    scenarios = cast(list[dict[str, Any]], document["scenarios"])
    candidate = deepcopy(scenarios[0])
    candidate["scenario_id"] = "catalog-candidate"
    candidate["name"] = "Catalog candidate"
    system = cast(dict[str, Any], candidate["system"])
    nodes = cast(list[dict[str, Any]], system["nodes"])
    capacity = cast(dict[str, Any], nodes[1]["capacity"])
    capacity["record"] = {
        "source_kind": "catalog",
        "catalog_id": "missing-capacity",
        "record_id": "capacity-a",
        "record_version": "1.0.0",
    }
    scenarios.append(candidate)
    document["catalog_manifests"] = [
        {
            "catalog_id": "missing-capacity",
            "catalog_version": "1.0.0",
            "content_hash": "sha256:" + "a" * 64,
            "source_kind": "user_snapshot",
            "resource_path": "missing-catalog.json",
            "expected_evidence_status": "unreviewed",
            "expected_licensing_status": "user_supplied",
        }
    ]
    data = json.dumps(document).encode()

    baseline = analyze_project_bytes(
        data,
        scenario_id="baseline",
        context=_context(),
    )
    candidate_outcome = analyze_project_bytes(
        data,
        scenario_id="catalog-candidate",
        context=_context(),
    )
    unselected = analyze_project_bytes(data, context=_context())

    assert isinstance(baseline, AnalysisRun)
    assert baseline.input.scenario_id == "baseline"
    assert isinstance(candidate_outcome, ValidationReport)
    assert candidate_outcome.status is ValidationStatus.RESOURCE_ERROR
    assert candidate_outcome.diagnostics[0].code == "CATALOG_RESOLUTION_UNAVAILABLE"
    assert isinstance(unselected, ValidationReport)
    assert unselected.status is ValidationStatus.RESOURCE_ERROR


def test_cable_trade_metrics_persist_at_assembly_scope(
    reference_bytes: bytes,
) -> None:
    data = json.dumps(variant_document(reference_bytes)).encode()

    run = _run(analyze_project_bytes(data, context=_context()))

    assert len(run.cable_results) == 1
    cable = run.cable_results[0]
    assert cable.cable_id == "cable-1"
    assert cable.trade is not None
    assert cable.trade.mass_kg == pytest.approx(0.00016)
    assert cable.trade.attenuation_db == pytest.approx(0.3)


def test_local_catalog_record_is_pinned_once_in_selected_run() -> None:
    run = _run(
        analyze_project_file(
            GLD_009,
            scenario_id="applicable-control",
            context=_context(),
        )
    )

    assert tuple(item.record_id for item in run.catalog_snapshot) == (
        "gld-009-approved-capacity",
    )
    assert run.catalog_snapshot[0].record_hash.startswith("sha256:")


def test_volatile_execution_metadata_does_not_change_result_identity(
    reference_bytes: bytes,
) -> None:
    first = _run(analyze_project_bytes(reference_bytes, context=_context()))
    second = _run(
        analyze_project_bytes(reference_bytes, context=_context(alternate=True))
    )

    assert first.input.project_fingerprint == second.input.project_fingerprint
    assert first.input.input_fingerprint == second.input.input_fingerprint
    assert first.result_fingerprint == second.result_fingerprint
    assert first.checksum != second.checksum


def test_scientific_input_change_changes_scenario_and_result_identity(
    reference_bytes: bytes,
) -> None:
    document = cast(dict[str, Any], json.loads(reference_bytes))
    sources = cast(
        list[dict[str, Any]],
        cast(dict[str, Any], document["scenarios"][0])["system"]["heat_sources"],
    )
    power = cast(dict[str, Any], sources[0]["power"])
    power["value"] = float(power["value"]) * 2.0

    baseline = _run(analyze_project_bytes(reference_bytes, context=_context()))
    changed = _run(
        analyze_project_bytes(json.dumps(document).encode(), context=_context())
    )

    assert baseline.input.input_fingerprint != changed.input.input_fingerprint
    assert baseline.result_fingerprint != changed.result_fingerprint
