import json
from datetime import UTC, datetime, timedelta, timezone
from typing import Any, cast

import pytest
from pydantic import ValidationError

from cryoopt.contracts.diagnostics import Diagnostic, Severity
from cryoopt.contracts.diff import (
    CableMetricId,
    CableStatusReference,
    DeltaStatus,
    DiffBasisSnapshot,
    DiffCatalogManifest,
    DiffMetricCell,
    DiffMetricRow,
    DiffModelVersion,
    DiffStatus,
    MetricScope,
    ReportOutcomeReference,
    RunOutcomeReference,
    ScenarioDiff,
    SourceValueStatus,
    StageMetricId,
)
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.run import (
    EngineIdentity,
    RunEnvironment,
    RunStatus,
)
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    FeasibilityStatus,
)
from cryoopt.contracts.validation import ValidationStatus

HASHES = tuple(f"sha256:{digit * 64}" for digit in "123456789abcdef")


def _basis(**changes: object) -> DiffBasisSnapshot:
    values: dict[str, object] = {
        "project_id": "project-1",
        "source_artifact_hash": HASHES[3],
        "project_fingerprint": HASHES[4],
        "fingerprint_policy": "sha256-f64-project-v1",
        "engine": EngineIdentity(package_version="0.1.0", build_id="build-1"),
        "model_versions": (
            DiffModelVersion(model_id="SM-BAL-001", model_version="1.0.0"),
        ),
        "catalog_manifests": (
            DiffCatalogManifest(
                catalog_id="catalog-a",
                catalog_version="1.0.0",
                manifest_hash=HASHES[8],
            ),
        ),
        "numerical_policy_id": "NUM-001",
        "numerical_policy_version": 1,
        "physical_constants_version": "CODATA-2018",
    }
    values.update(changes)
    return DiffBasisSnapshot(**values)  # type: ignore[arg-type]


def _run(
    scenario_id: str,
    *,
    applicability: ApplicabilityStatus = ApplicabilityStatus.APPLICABLE,
) -> RunOutcomeReference:
    return RunOutcomeReference(
        scenario_id=scenario_id,
        basis=_basis(),
        run_id=f"run-{scenario_id}",
        artifact_hash=HASHES[0],
        input_fingerprint=HASHES[1],
        result_fingerprint=HASHES[2],
        status=RunStatus(
            calculation_status=CalculationStatus.COMPLETE,
            applicability_status=applicability,
            evidence_status=EvidenceStatus.UNREVIEWED,
            feasibility_status=FeasibilityStatus.FEASIBLE,
        ),
        stage_ids=("stage-a",),
    )


def _cell(scenario_id: str, value: float, baseline: float) -> DiffMetricCell:
    absolute = value - baseline
    return DiffMetricCell(
        scenario_id=scenario_id,
        source_value=value,
        source_status=SourceValueStatus.AVAILABLE,
        absolute_delta=absolute,
        absolute_status=DeltaStatus.AVAILABLE,
        relative_delta=absolute / abs(baseline),
        relative_status=DeltaStatus.AVAILABLE,
    )


def _metrics() -> tuple[DiffMetricRow, ...]:
    units = {
        StageMetricId.CAPACITY: "W",
        StageMetricId.CAPACITY_REQUIRED: "W",
        StageMetricId.COOLING_REQUIRED: "W",
        StageMetricId.MARGIN: "W",
        StageMetricId.RESERVE_FRACTION: "1",
        StageMetricId.SIGNED_BALANCE: "W",
        StageMetricId.UTILIZATION: "1",
    }
    return tuple(
        DiffMetricRow(
            scope=MetricScope.STAGE,
            stage_id="stage-a",
            metric_id=metric_id,
            unit=cast(Any, units[metric_id]),
            cells=(
                _cell("baseline", 4.0, 4.0),
                _cell("candidate", 6.0, 4.0),
            ),
        )
        for metric_id in sorted(StageMetricId, key=lambda item: item.value)
    )


def _cable_status(
    cable_id: str = "cable-a",
    *,
    calculation: CalculationStatus = CalculationStatus.COMPLETE,
    applicability: ApplicabilityStatus = ApplicabilityStatus.APPLICABLE,
) -> CableStatusReference:
    return CableStatusReference(
        cable_id=cable_id,
        calculation_status=calculation,
        applicability_status=applicability,
    )


def _cable_metrics(
    source_status: SourceValueStatus,
    delta_status: DeltaStatus,
    code: str,
) -> tuple[DiffMetricRow, ...]:
    units = {
        CableMetricId.ATTENUATION: "dB",
        CableMetricId.DELAY: "s",
        CableMetricId.INPUT_POWER: "W",
        CableMetricId.LOST_POWER: "W",
        CableMetricId.MASS: "kg",
        CableMetricId.OUTPUT_POWER: "W",
    }
    baseline = _cell("baseline", 4.0, 4.0)
    candidate = DiffMetricCell(
        scenario_id="candidate",
        source_value=None,
        source_status=source_status,
        absolute_delta=None,
        absolute_status=delta_status,
        relative_delta=None,
        relative_status=delta_status,
        diagnostic_codes=(code,),
    )
    return tuple(
        DiffMetricRow(
            scope=MetricScope.CABLE,
            cable_id="cable-a",
            metric_id=metric_id,
            unit=cast(Any, units[metric_id]),
            cells=(baseline, candidate),
        )
        for metric_id in sorted(CableMetricId, key=lambda item: item.value)
    )


def _document(**changes: object) -> ScenarioDiff:
    values: dict[str, object] = {
        "comparison_id": "diff-1",
        "created_at_utc": datetime(2026, 8, 4, 12, tzinfo=UTC),
        "engine": EngineIdentity(package_version="0.1.0", build_id="build-1"),
        "project_id": "project-1",
        "source_artifact_hash": HASHES[3],
        "project_fingerprint": HASHES[4],
        "project_fingerprint_policy": "sha256-f64-project-v1",
        "scenario_outcomes": (_run("baseline"), _run("candidate")),
        "baseline_scenario_id": "baseline",
        "metrics": _metrics(),
        "comparison_status": DiffStatus.COMPLETE,
        "diagnostics": (),
        "comparison_fingerprint": HASHES[5],
        "comparison_fingerprint_policy": "sha256-f64-comparison-v1",
        "environment": RunEnvironment(
            python_version="3.12.0",
            platform="test",
            dependencies=("pydantic==2.10", "scipy==1.15"),
        ),
        "artifact_hash_policy": "sha256-json-artifact-v1",
        "artifact_hash": HASHES[6],
    }
    values.update(changes)
    return ScenarioDiff(**values)  # type: ignore[arg-type]


def _payload() -> dict[str, Any]:
    return _document().model_dump(mode="json")


def _reject(payload: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        ScenarioDiff.model_validate_json(json.dumps(payload), strict=True)


def test_complete_diff_is_deeply_frozen_and_tagged() -> None:
    diff = _document()

    assert diff.status is DiffStatus.COMPLETE
    assert isinstance(diff.scenario_outcomes[0], RunOutcomeReference)
    with pytest.raises(ValidationError):
        diff.metrics[0].cells[0].source_value = 9.0


def test_outcomes_baseline_rows_cells_and_diagnostics_are_canonical() -> None:
    payload = _payload()
    payload["scenario_outcomes"].reverse()
    _reject(payload, "scenario outcomes must be unique and ordered")

    payload = _payload()
    payload["baseline_scenario_id"] = "absent"
    _reject(payload, "exactly one baseline outcome")

    payload = _payload()
    payload["metrics"][0]["cells"].reverse()
    _reject(payload, "cells must match the ordered scenario outcomes")

    payload = _payload()
    payload["diagnostics"] = [
        {
            "code": "SECOND_ERROR",
            "severity": "error",
            "message": "second",
            "path": "/z",
        },
        {
            "code": "FIRST_ERROR",
            "severity": "error",
            "message": "first",
            "path": "/a",
        },
    ]
    _reject(payload, "diagnostics must be unique and ordered")


def test_diff_bases_require_canonical_pins_and_consistent_identity() -> None:
    with pytest.raises(ValidationError, match="model versions must be unique"):
        _basis(
            model_versions=(
                DiffModelVersion(model_id="SM-CND-001", model_version="1.0.0"),
                DiffModelVersion(model_id="SM-BAL-001", model_version="1.0.0"),
            )
        )
    with pytest.raises(ValidationError, match="catalog manifests must be unique"):
        _basis(
            catalog_manifests=(
                DiffCatalogManifest(
                    catalog_id="catalog-b",
                    catalog_version="1.0.0",
                    manifest_hash=HASHES[8],
                ),
                DiffCatalogManifest(
                    catalog_id="catalog-a",
                    catalog_version="1.0.0",
                    manifest_hash=HASHES[9],
                ),
            )
        )

    payload = _payload()
    payload["scenario_outcomes"][0]["basis"]["project_fingerprint"] = HASHES[9]
    _reject(payload, "project identity must match the baseline basis")

    payload = _payload()
    payload["scenario_outcomes"][1]["basis"]["physical_constants_version"] = (
        "CODATA-2022"
    )
    _reject(payload, "non-failed scenario outcomes must share one basis")

    payload = _payload()
    payload["engine"]["build_id"] = "different-build"
    _reject(payload, "engine must match the baseline basis engine")


def test_failed_diff_preserves_each_incompatible_basis() -> None:
    issue = Diagnostic(
        code="COMPARISON_INCOMPATIBLE_RUN",
        severity=Severity.ERROR,
        message="incompatible",
        path="/outcomes/candidate/basis",
        object_id="candidate",
    )
    candidate = _run("candidate").model_copy(
        update={"basis": _basis(physical_constants_version="CODATA-2022")}
    )

    document = _document(
        scenario_outcomes=(_run("baseline"), candidate),
        metrics=(),
        comparison_status=DiffStatus.FAILED,
        diagnostics=(issue,),
    )

    assert document.scenario_outcomes[0].basis != document.scenario_outcomes[1].basis
    restored = ScenarioDiff.model_validate_json(document.model_dump_json(), strict=True)
    assert restored.scenario_outcomes[1].basis == candidate.basis


def test_metric_registry_units_and_exact_deltas_are_enforced() -> None:
    payload = _payload()
    payload["metrics"].pop()
    _reject(payload, "every selected scenario must contain its metric registry")

    payload = _payload()
    payload["metrics"][0]["unit"] = "1"
    _reject(payload, "metric unit must match the metric registry")

    payload = _payload()
    payload["metrics"][0]["cells"][1]["absolute_delta"] = 3.0
    _reject(payload, "cell deltas must match source values")

    payload = _payload()
    payload["metrics"][0]["scope"] = "cable"
    _reject(payload, "metric identity must match its scope")


def test_cell_value_presence_and_diagnostic_codes_follow_statuses() -> None:
    payload = _payload()
    payload["metrics"][0]["cells"][0]["source_value"] = None
    _reject(payload, "source value presence must match source status")

    payload = _payload()
    payload["metrics"][0]["cells"][1]["diagnostic_codes"] = [
        "COMPARISON_NUMERIC_INVALID"
    ]
    _reject(payload, "cell diagnostic codes must match delta status")

    payload = _payload()
    candidate = payload["metrics"][0]["cells"][1]
    candidate.update(
        source_value=None,
        source_status="stage_missing",
        absolute_delta=None,
        absolute_status="source_unavailable",
        relative_delta=None,
        relative_status="source_unavailable",
        diagnostic_codes=["COMPARISON_METRIC_UNAVAILABLE"],
    )
    _reject(payload, "source status must match its outcome and metric scope")


def test_zero_baseline_requires_only_relative_delta_to_be_undefined() -> None:
    rows = []
    for row in _metrics():
        baseline = DiffMetricCell(
            scenario_id="baseline",
            source_value=0.0,
            source_status=SourceValueStatus.AVAILABLE,
            absolute_delta=0.0,
            absolute_status=DeltaStatus.AVAILABLE,
            relative_delta=None,
            relative_status=DeltaStatus.RELATIVE_UNDEFINED,
            diagnostic_codes=("COMPARISON_RELATIVE_DELTA_UNDEFINED",),
        )
        candidate = DiffMetricCell(
            scenario_id="candidate",
            source_value=2.0,
            source_status=SourceValueStatus.AVAILABLE,
            absolute_delta=2.0,
            absolute_status=DeltaStatus.AVAILABLE,
            relative_delta=None,
            relative_status=DeltaStatus.RELATIVE_UNDEFINED,
            diagnostic_codes=("COMPARISON_RELATIVE_DELTA_UNDEFINED",),
        )
        rows.append(row.model_copy(update={"cells": (baseline, candidate)}))

    assert _document(metrics=tuple(rows)).status is DiffStatus.COMPLETE


def test_report_reference_is_retained_without_an_input_fingerprint() -> None:
    report = ReportOutcomeReference(
        scenario_id="candidate",
        basis=_basis(),
        report_id="report-candidate",
        artifact_hash=HASHES[7],
        status=ValidationStatus.RESOURCE_ERROR,
    )
    rows = []
    for row in _metrics():
        unavailable = DiffMetricCell(
            scenario_id="candidate",
            source_value=None,
            source_status=SourceValueStatus.OUTCOME_UNAVAILABLE,
            absolute_delta=None,
            absolute_status=DeltaStatus.OUTCOME_INELIGIBLE,
            relative_delta=None,
            relative_status=DeltaStatus.OUTCOME_INELIGIBLE,
            diagnostic_codes=("COMPARISON_OUTCOME_INELIGIBLE",),
        )
        rows.append(row.model_copy(update={"cells": (row.cells[0], unavailable)}))

    document = _document(
        scenario_outcomes=(_run("baseline"), report),
        metrics=tuple(rows),
        comparison_status=DiffStatus.INCOMPLETE,
    )

    payload = document.model_dump(mode="json")
    assert payload["scenario_outcomes"][1]["outcome_type"] == "validation_report"
    assert "input_fingerprint" not in payload["scenario_outcomes"][1]


@pytest.mark.parametrize(
    ("source_status", "cable_status", "delta_status", "code"),
    (
        (
            SourceValueStatus.CABLE_MISSING,
            None,
            DeltaStatus.SOURCE_UNAVAILABLE,
            "COMPARISON_METRIC_UNAVAILABLE",
        ),
        (
            SourceValueStatus.CABLE_UNAVAILABLE,
            _cable_status(
                calculation=CalculationStatus.INCOMPLETE,
                applicability=ApplicabilityStatus.OUT_OF_DOMAIN,
            ),
            DeltaStatus.OUTCOME_INELIGIBLE,
            "COMPARISON_OUTCOME_INELIGIBLE",
        ),
        (
            SourceValueStatus.METRIC_UNAVAILABLE,
            _cable_status(),
            DeltaStatus.SOURCE_UNAVAILABLE,
            "COMPARISON_METRIC_UNAVAILABLE",
        ),
    ),
)
def test_cable_rows_distinguish_missing_unavailable_and_optional_null(
    source_status: SourceValueStatus,
    cable_status: CableStatusReference | None,
    delta_status: DeltaStatus,
    code: str,
) -> None:
    baseline = _run("baseline").model_copy(
        update={"cable_statuses": (_cable_status(),)}
    )
    candidate_statuses = () if cable_status is None else (cable_status,)
    candidate = _run("candidate").model_copy(
        update={"cable_statuses": candidate_statuses}
    )
    document = _document(
        scenario_outcomes=(baseline, candidate),
        metrics=(*_metrics(), *_cable_metrics(source_status, delta_status, code)),
        comparison_status=DiffStatus.INCOMPLETE,
    )

    cable_row = next(row for row in document.metrics if row.scope is MetricScope.CABLE)
    assert cable_row.stage_id is None
    assert cable_row.cable_id == "cable-a"
    assert cable_row.cells[1].source_status is source_status


def test_run_reference_target_summaries_are_unique_and_ordered() -> None:
    with pytest.raises(ValidationError, match="stage references"):
        _run("candidate").model_copy(update={"stage_ids": ("z", "a")})
    with pytest.raises(ValidationError, match="cable status references"):
        _run("candidate").model_copy(
            update={"cable_statuses": (_cable_status("z"), _cable_status("a"))}
        )


def test_failed_diff_requires_error_diagnostics_and_no_rows() -> None:
    issue = Diagnostic(
        code="COMPARISON_INCOMPATIBLE_RUN",
        severity=Severity.ERROR,
        message="incompatible",
        path="/scenario_outcomes/candidate",
        object_id="candidate",
    )
    document = _document(
        metrics=(),
        comparison_status=DiffStatus.FAILED,
        diagnostics=(issue,),
    )
    assert document.status is DiffStatus.FAILED

    payload = document.model_dump(mode="json")
    payload["metrics"] = _payload()["metrics"]
    _reject(payload, "failed scenario diff cannot contain metric rows")


@pytest.mark.parametrize(
    ("field", "value", "message"),
    (
        ("comparison_status", "incomplete", "status must match"),
        ("comparison_fingerprint_policy", "unknown", "unsupported fingerprint"),
        ("artifact_hash_policy", "unknown", "unsupported fingerprint"),
        (
            "created_at_utc",
            datetime(
                2026,
                8,
                4,
                12,
                tzinfo=timezone(timedelta(hours=1)),
            ).isoformat(),
            "timestamp must use UTC",
        ),
    ),
)
def test_top_level_status_policy_and_time_are_admissible_only_when_consistent(
    field: str, value: object, message: str
) -> None:
    payload = _payload()
    payload[field] = value
    _reject(payload, message)


def test_valid_validation_report_cannot_stand_in_for_a_run() -> None:
    with pytest.raises(ValidationError, match="report outcomes must be non-valid"):
        ReportOutcomeReference(
            scenario_id="candidate",
            basis=_basis(),
            report_id="report-candidate",
            artifact_hash=HASHES[7],
            status=ValidationStatus.VALID,
        )
