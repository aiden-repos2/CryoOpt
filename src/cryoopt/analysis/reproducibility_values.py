"""Select the numbers and status fields to check across runs."""

from collections.abc import Callable, Mapping

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.run import AnalysisRun
from cryoopt.fingerprint_encoding import canonical_json_bytes
from cryoopt.json_types import JsonValue

type NumericValue = tuple[str, str, float | None]
_STAGE_POWER_FIELDS = (
    "known_heat_in_subtotal_w",
    "known_heat_out_subtotal_w",
    "gross_heat_in_w",
    "gross_heat_out_w",
    "signed_balance_w",
    "cooling_required_w",
    "heating_required_w",
    "capacity_comparison_balance_w",
    "capacity_required_w",
    "capacity_w",
    "margin_w",
)
_STAGE_DIMENSIONLESS_FIELDS = (
    "utilization",
    "reserve_fraction",
    "reserve_threshold",
)
_TRADE_FIELDS = {
    "mass_kg": ("mass", "kg"),
    "delay_s": ("duration", "s"),
    "attenuation_db": ("attenuation", "dB"),
    "input_power_w": ("power", "W"),
    "output_power_w": ("power", "W"),
    "lost_power_w": ("power", "W"),
}


def compatibility_values(run: AnalysisRun) -> dict[str, str]:
    values: dict[str, str] = {}
    _add(values, "/run_schema_version", run.run_schema_version)
    _add(values, "/engine/package_version", run.engine.package_version)
    _add(values, "/input/project_id", run.input.project_id)
    _add(values, "/input/scenario_id", run.input.scenario_id)
    _add(values, "/input/project_fingerprint", run.input.project_fingerprint)
    _add(
        values,
        "/input/project_fingerprint_policy",
        run.input.project_fingerprint_policy,
    )
    _add(values, "/input/scenario_fingerprint", run.input.input_fingerprint)
    _add(values, "/input/fingerprint_policy", run.input.fingerprint_policy)
    _add(values, "/result_fingerprint_policy", run.result_fingerprint_policy)
    _flatten(values, "/numerical_policy", run.numerical_policy.model_dump(mode="json"))
    _records_by_key(
        values,
        "/catalog_snapshot",
        run.catalog_snapshot,
        lambda item: f"{item.catalog_id}/{item.record_id}/{item.record_version}",
        transform=lambda item: item.model_dump(
            mode="json", exclude={"record_snapshot"}
        ),
    )
    _records_by_key(
        values,
        "/evidence_snapshot",
        run.evidence_snapshot,
        lambda item: item.model_id,
    )
    return values


def numeric_values(run: AnalysisRun) -> dict[str, NumericValue]:
    values: dict[str, NumericValue] = {}
    for contribution in run.contributions:
        prefix = f"/contributions/{contribution.contribution_id}"
        values[f"{prefix}/heat_current_w"] = (
            "power",
            "W",
            contribution.heat_current_w,
        )
        for entry in contribution.ledger_entries:
            values[f"{prefix}/ledger_entries/{entry.node_id}/signed_heat_w"] = (
                "power",
                "W",
                entry.signed_heat_w,
            )
        metrics = contribution.cable_metrics
        if metrics is not None:
            for field_name, (kind, unit) in _TRADE_FIELDS.items():
                values[f"{prefix}/cable_metrics/{field_name}"] = (
                    kind,
                    unit,
                    getattr(metrics, field_name),
                )
    for cable in run.cable_results:
        trade = cable.trade
        if trade is None:
            continue
        prefix = f"/cable_results/{cable.cable_id}/trade"
        for field_name, (kind, unit) in _TRADE_FIELDS.items():
            values[f"{prefix}/{field_name}"] = (
                kind,
                unit,
                getattr(trade, field_name),
            )
    for stage in run.stage_balances:
        prefix = f"/stage_balances/{stage.stage_id}"
        for field_name in _STAGE_POWER_FIELDS:
            values[f"{prefix}/{field_name}"] = (
                "power",
                "W",
                getattr(stage, field_name),
            )
        for field_name in _STAGE_DIMENSIONLESS_FIELDS:
            values[f"{prefix}/{field_name}"] = (
                "dimensionless",
                "1",
                getattr(stage, field_name),
            )
    values["/system_balance/boundary_residual_w"] = (
        "power",
        "W",
        run.system_balance.boundary_residual_w,
    )
    values["/system_balance/conservation_tolerance_w"] = (
        "power",
        "W",
        run.system_balance.conservation_tolerance_w,
    )
    return values


def nonnumeric_values(run: AnalysisRun) -> dict[str, str]:
    values: dict[str, str] = {}
    _records_by_key(
        values,
        "/contributions",
        run.contributions,
        lambda item: item.contribution_id,
        transform=_categorical_contribution,
    )
    _records_by_key(
        values,
        "/cable_results",
        run.cable_results,
        lambda item: item.cable_id,
        transform=_categorical_cable,
    )
    _records_by_key(
        values,
        "/stage_balances",
        run.stage_balances,
        lambda item: item.stage_id,
        transform=_categorical_stage,
    )
    system = run.system_balance.model_dump(
        mode="json",
        exclude={"boundary_residual_w", "conservation_tolerance_w"},
    )
    _flatten(values, "/system_balance", system)
    _flatten(values, "/status", run.status.model_dump(mode="json"))
    diagnostics = tuple(_stable_diagnostic(item) for item in run.diagnostics)
    _flatten(values, "/diagnostics", diagnostics)
    return values


def _categorical_contribution(value: object) -> JsonValue:
    from cryoopt.contracts.contributions import Contribution

    assert isinstance(value, Contribution)
    payload = value.model_dump(
        mode="json", exclude={"heat_current_w", "ledger_entries", "cable_metrics"}
    )
    payload["ledger_node_ids"] = [item.node_id for item in value.ledger_entries]
    metrics = value.cable_metrics
    payload["cable_metrics_present"] = metrics is not None
    if metrics is not None:
        payload["cable_metric_diagnostic_codes"] = list(metrics.diagnostic_codes)
    return payload


def _categorical_cable(value: object) -> JsonValue:
    from cryoopt.contracts.cable_results import CableAssemblyResult

    assert isinstance(value, CableAssemblyResult)
    payload = value.model_dump(mode="json", exclude={"trade"})
    payload["trade_present"] = value.trade is not None
    if value.trade is not None:
        payload["attenuation_basis"] = value.trade.attenuation_basis
        payload["trade_diagnostic_codes"] = list(value.trade.diagnostic_codes)
    return payload


def _categorical_stage(value: object) -> JsonValue:
    from cryoopt.contracts.balances import StageBalance

    assert isinstance(value, StageBalance)
    return value.model_dump(
        mode="json",
        exclude={*_STAGE_POWER_FIELDS, *_STAGE_DIMENSIONLESS_FIELDS},
    )


def _stable_diagnostic(value: object) -> JsonValue:
    from cryoopt.contracts.diagnostics import Diagnostic

    assert isinstance(value, Diagnostic)
    return {
        "code": value.code,
        "severity": value.severity.value,
        "path": value.path,
        "object_id": value.object_id,
        "context": value.model_dump(mode="json")["context"],
        "caused_by": value.caused_by,
    }


def _records_by_key[RecordT: FrozenContract](
    output: dict[str, str],
    prefix: str,
    records: tuple[RecordT, ...],
    key: Callable[[RecordT], str],
    *,
    transform: Callable[[RecordT], JsonValue] | None = None,
) -> None:
    for item in records:
        record_key = _pointer_segment(key(item))
        payload = item.model_dump(mode="json") if transform is None else transform(item)
        _flatten(output, f"{prefix}/{record_key}", payload)


def _flatten(output: dict[str, str], path: str, value: object) -> None:
    if isinstance(value, Mapping):
        _add(output, f"{path}/$container", f"object:{len(value)}")
        for key, item in sorted(value.items()):
            _flatten(output, f"{path}/{_pointer_segment(str(key))}", item)
    elif isinstance(value, (list, tuple)):
        _add(output, f"{path}/$container", f"array:{len(value)}")
        for index, item in enumerate(value):
            _flatten(output, f"{path}/{index}", item)
    else:
        _add(output, path, value)


def _add(output: dict[str, str], path: str, value: object) -> None:
    output[path] = canonical_json_bytes(value).decode("utf-8")


def _pointer_segment(value: str) -> str:
    return value.replace("~", "~0").replace("/", "~1")


__all__ = [
    "NumericValue",
    "compatibility_values",
    "nonnumeric_values",
    "numeric_values",
]
