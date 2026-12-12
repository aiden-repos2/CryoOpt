"""Link each study table cell to its saved value."""

from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.visualization.view_cells import ViewSource, source_cell, source_statuses
from cryoopt.visualization.view_types import TableColumn, ViewRow, ViewSpec

type Field = tuple[str, str, str | None]

_FIELDS: dict[str, tuple[Field, ...]] = {
    "device": (
        ("/outcome/state", "State", None),
        ("/outcome/reason", "Reason", None),
        ("/qubit_frequency_hz", "Qubit frequency (Hz)", "Hz"),
        ("/max_excited_population", "Max excited population", "1"),
        ("/qubit_temperature_k", "Qubit temperature (K)", "K"),
        ("/excited_population", "Excited population", "1"),
        ("/qubit_limit_k", "Qubit limit (K)", "K"),
        ("/qubit_budget_met", "Qubit budget met", None),
        ("/readout_frequency_hz", "Readout frequency (Hz)", "Hz"),
        ("/max_readout_occupation", "Max readout occupation", "1"),
        ("/readout_temperature_k", "Readout temperature (K)", "K"),
        ("/readout_occupation", "Readout occupation", "1"),
        ("/readout_limit_k", "Readout limit (K)", "K"),
        ("/readout_budget_met", "Readout budget met", None),
    ),
    "circulation": (
        ("/outcome/state", "State", None),
        ("/outcome/reason", "Reason", None),
        ("/applicability", "Applicability", None),
        ("/heat_load_w", "Heat load (W)", "W"),
        ("/required_flow_mol_s", "Required flow (mol/s)", "mol/s"),
        ("/available_flow_limit_mol_s", "Flow limit (mol/s)", "mol/s"),
        ("/flow_limit_met", "Flow limit met", None),
        ("/reference_crossing_k", "Reference crossing (K)", "K"),
    ),
    "envelope": (
        ("/outcome/state", "State", None),
        ("/outcome/reason", "Reason", None),
        ("/applicability", "Applicability", None),
        ("/feasibility_status", "Feasibility", None),
        ("/study_lower_k", "Study lower (K)", "K"),
        ("/study_upper_k", "Study upper (K)", "K"),
        ("/feasible_lower_k", "Feasible lower (K)", "K"),
        ("/feasible_upper_k", "Feasible upper (K)", "K"),
        ("/upper_branch_unbounded", "Upper branch unbounded", None),
    ),
    "cost": (
        ("/outcome/state", "State", None),
        ("/outcome/reason", "Reason", None),
        ("/currency", "Currency", None),
        ("/price_year", "Price year", None),
        ("/horizon_years", "Horizon (years)", "years"),
        ("/equipment_power_w", "Equipment power (W)", "W"),
        ("/operating_hours_per_year", "Hours per year", "h/year"),
        ("/tariff_per_kwh", "Tariff", None),
        ("/capital_total", "Capital", None),
        ("/annual_electricity", "Annual electricity", None),
        ("/annual_maintenance", "Annual maintenance", None),
        ("/annual_helium", "Annual helium", None),
        ("/annual_operating_total", "Annual operating", None),
        ("/ownership_total", "Ownership total", None),
    ),
    "operating_case": (
        ("/workload_id", "Workload", None),
        ("/kind", "Case kind", None),
        ("/required_for_decision", "Required", None),
        ("/channel_requirements_met", "Channels met", None),
        ("/thermal_limits_met", "Thermal limits met", None),
        ("/overall_requirements_met", "Requirements met", None),
        ("/smallest_stage_margin_w", "Smallest stage margin (W)", "W"),
    ),
}

_FIT_SUMMARY: tuple[Field, ...] = (
    ("/outcome/state", "State", None),
    ("/outcome/reason", "Reason", None),
    ("/dataset_id", "Dataset", None),
    ("/target_stage_id", "Target stage", None),
    ("/load_reference", "Load reference", None),
    (
        "/predeclared_holdout_threshold_status",
        "Predeclared held-out error threshold",
        None,
    ),
)

_LOAD_LIMITS = {
    "power_min_w": "Minimum added power",
    "power_max_w": "Maximum added power",
    "q50_min_w": "Minimum 50 K load",
    "q50_max_w": "Maximum 50 K load",
    "q4_min_w": "Minimum 4 K load",
    "q4_max_w": "Maximum 4 K load",
}

_FIT_CANDIDATE: tuple[Field, ...] = (
    ("/family", "Family", None),
    ("/outcome/state", "State", None),
    ("/outcome/reason", "Reason", None),
    ("/calibration_rmse_k", "Calibration RMSE (K)", "K"),
    ("/holdout_mae_k", "Holdout MAE (K)", "K"),
    ("/holdout_rmse_k", "Holdout RMSE (K)", "K"),
    ("/holdout_max_error_k", "Holdout max error (K)", "K"),
)


def study_views(run: AnalysisRunV2, source: ViewSource) -> tuple[ViewSpec, ...]:
    views = []
    for name, fields in _FIELDS.items():
        if getattr(run.study_results, name) is not None:
            views.append(_table(run, source, name, fields, (f"/study_results/{name}",)))
    cost = run.study_results.cost
    if cost is not None and cost.missing_categories:
        views.append(
            _table(
                run,
                source,
                "cost-missing-categories",
                (("", "Missing category", None),),
                tuple(
                    f"/study_results/cost/missing_categories/{index}"
                    for index in range(len(cost.missing_categories))
                ),
            )
        )
    if run.study_results.fit is not None:
        fit = run.study_results.fit
        summary = _FIT_SUMMARY
        if fit.accepted_family is not None:
            summary += (
                ("/accepted_family", "Accepted response", None),
                ("/installation_id", "Installation", None),
                ("/operating_configuration_id", "Configuration", None),
                ("/operating_state_id", "Operating state", None),
                *(
                    (f"/declared_domain_si/{key}", f"{label} (W)", "W")
                    for key, label in _LOAD_LIMITS.items()
                    if key in fit.declared_domain_si
                ),
            )
        views.append(_table(run, source, "fit", summary, ("/study_results/fit",)))
        if run.study_results.fit.candidates:
            bases = tuple(
                f"/study_results/fit/candidates/{index}"
                for index in range(len(run.study_results.fit.candidates))
            )
            views.append(_table(run, source, "fit-candidates", _FIT_CANDIDATE, bases))
            for index, candidate in enumerate(run.study_results.fit.candidates):
                if not candidate.coefficients:
                    continue
                coefficient_fields: tuple[Field, ...] = (
                    ("/family", "Family", None),
                    *(
                        (
                            f"/coefficients/{name}",
                            f"{name} ({candidate.coefficient_units[name]})",
                            candidate.coefficient_units[name],
                        )
                        for name in candidate.coefficients
                    ),
                )
                views.append(
                    _table(
                        run,
                        source,
                        f"fit-coefficients-{index}",
                        coefficient_fields,
                        (bases[index],),
                    )
                )
    return tuple(views)


def _table(
    run: AnalysisRunV2,
    source: ViewSource,
    name: str,
    fields: tuple[Field, ...],
    bases: tuple[str, ...],
) -> ViewSpec:
    rows = []
    for index, base in enumerate(bases):
        tags = (
            source_statuses(source, base + "/outcome", ("state",))
            if name not in {"operating_case", "cost-missing-categories"}
            else ()
        )
        row_id = f"{name}:{index}"
        rows.append(
            ViewRow(
                row_id,
                tuple(
                    source_cell(
                        source,
                        f"study:{row_id}:{field}",
                        base + path,
                        unit=unit if name != "cost" else _cost_unit(run, field, unit),
                        statuses=tags,
                        missing_text="No reason recorded"
                        if field == "reason"
                        else "Unavailable",
                    )
                    for path, field, unit in fields
                ),
            )
        )
    notices: tuple[str, ...] = (
        "Values and states are copied from the saved run; missing is not zero.",
    )
    if name == "fit":
        notices += (
            "Meeting a held-out error threshold does not qualify the "
            "entire hardware or engineering claim.",
        )
    return ViewSpec(
        f"study-{name}",
        "table",
        f"Study {name.replace('-', ' ')}",
        run.checksum,
        run.result_fingerprint,
        tuple(TableColumn(label, label) for _, label, _ in fields),
        tuple(rows),
        notices=notices,
    )


def _cost_unit(run: AnalysisRunV2, field: str, unit: str | None) -> str | None:
    cost = run.study_results.cost
    if field == "Tariff":
        return f"{cost.currency}/kWh" if cost is not None else None
    if field in {
        "Capital",
        "Annual electricity",
        "Annual maintenance",
        "Annual helium",
        "Annual operating",
        "Ownership total",
    }:
        return cost.currency if cost is not None else None
    return unit


__all__ = ["study_views"]
