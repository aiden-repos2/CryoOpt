import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest
from pydantic import ValidationError
from tests.unit._typed_fixture import variant_document

from cryoopt.application.analyze_project import (
    analyze_project_bytes,
    analyze_project_file,
)
from cryoopt.application.run_context import RunContext
from cryoopt.contracts.run import AnalysisRun, RunEnvironment
from cryoopt.io.run_json import analysis_run_json

ROOT = Path(__file__).parents[2]
GLD_009 = ROOT / "examples/golden/gld_009/project.json"


def _context() -> RunContext:
    return RunContext(
        run_id="run-contract",
        created_at_utc=datetime(2026, 8, 4, 12, 0, tzinfo=UTC),
        environment=RunEnvironment(
            python_version="3.12.0",
            platform="test",
            dependencies=("pint==0.24", "pydantic==2.10", "scipy==1.15"),
        ),
    )


def _payload(run: AnalysisRun) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(analysis_run_json(run)))


def _inline_run(reference_bytes: bytes) -> AnalysisRun:
    run = analyze_project_bytes(reference_bytes, context=_context())
    assert isinstance(run, AnalysisRun)
    return run


def _cable_run(reference_bytes: bytes) -> AnalysisRun:
    data = json.dumps(variant_document(reference_bytes)).encode()
    run = analyze_project_bytes(data, context=_context())
    assert isinstance(run, AnalysisRun)
    return run


def _reject(payload: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        AnalysisRun.model_validate_json(json.dumps(payload), strict=True)


def test_run_requires_exact_model_evidence_coverage(reference_bytes: bytes) -> None:
    payload = _payload(_inline_run(reference_bytes))
    payload["evidence_snapshot"].pop()

    _reject(payload, "pin every selected model")


def test_run_requires_supported_identity_policies(reference_bytes: bytes) -> None:
    payload = _payload(_inline_run(reference_bytes))
    payload["result_fingerprint_policy"] = "sha256-unknown-v1"

    _reject(payload, "unsupported fingerprint policy")


def test_run_requires_canonical_result_order(reference_bytes: bytes) -> None:
    payload = _payload(_inline_run(reference_bytes))
    contributions = payload["contributions"]
    assert len(contributions) > 1
    contributions.reverse()

    _reject(payload, "contributions must be unique and ordered")


def test_run_stage_links_must_match_ledger_ownership(reference_bytes: bytes) -> None:
    payload = _payload(_inline_run(reference_bytes))
    payload["stage_balances"][0]["contribution_ids"] = ("unrelated-contribution",)

    _reject(payload, "stage contribution IDs must match")


def test_run_dependencies_are_unique_and_ordered(reference_bytes: bytes) -> None:
    payload = _payload(_inline_run(reference_bytes))
    payload["environment"]["dependencies"].reverse()

    _reject(payload, "dependencies must be unique and ordered")


def test_catalog_run_requires_every_consumed_record_pin() -> None:
    run = analyze_project_file(
        GLD_009,
        scenario_id="applicable-control",
        context=_context(),
    )
    assert isinstance(run, AnalysisRun)
    payload = _payload(run)
    payload["catalog_snapshot"] = []

    _reject(payload, "pin every consumed record")


def test_cable_result_must_link_all_segment_contributions(
    reference_bytes: bytes,
) -> None:
    payload = _payload(_cable_run(reference_bytes))
    payload["cable_results"][0]["contribution_ids"] = ("wrong-segment",)

    _reject(payload, "reference all owned segments")


def test_run_requires_a_result_for_every_source_cable(reference_bytes: bytes) -> None:
    payload = _payload(_cable_run(reference_bytes))
    payload["cable_results"] = []

    _reject(payload, "exactly one cable result per source assembly")


def test_run_rejects_cable_results_without_a_source_assembly(
    reference_bytes: bytes,
) -> None:
    payload = _payload(_cable_run(reference_bytes))
    extra = dict(payload["cable_results"][0])
    extra["cable_id"] = "cable-extra"
    payload["cable_results"].append(extra)

    _reject(payload, "exactly one cable result per source assembly")


def test_run_rejects_aggregate_metrics_on_cable_segments(
    reference_bytes: bytes,
) -> None:
    payload = _payload(_cable_run(reference_bytes))
    segment = next(
        item for item in payload["contributions"] if item["owner_id"] == "cable-1"
    )
    segment["cable_metrics"] = {"mass_kg": 0.001}

    _reject(payload, "aggregate cable metrics belong only in cable results")
