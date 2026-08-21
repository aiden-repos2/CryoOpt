"""Evaluate only cost categories explicitly supplied by the researcher."""

from cryoopt.contracts.study_cost import CostRequest
from cryoopt.contracts.study_results import CostStudyResult, PackageOutcome
from cryoopt.physics.costs import annual_electricity_cost, item_total, ownership_cost


def evaluate_cost_study(request: CostRequest) -> CostStudyResult:
    amounts = {
        category: tuple(
            float(item.amount)
            for item in request.line_items
            if item.category == category
        )
        for category in ("capital", "annual_maintenance", "annual_helium_loss")
    }
    capital = item_total(amounts["capital"]) if amounts["capital"] else None
    maintenance = (
        item_total(amounts["annual_maintenance"])
        if amounts["annual_maintenance"]
        else None
    )
    helium = (
        item_total(amounts["annual_helium_loss"])
        if amounts["annual_helium_loss"]
        else None
    )
    electricity = None
    if (
        request.equipment_power is not None
        and request.operating_hours_per_year is not None
        and request.tariff_per_kwh is not None
    ):
        electricity = annual_electricity_cost(
            request.equipment_power.to_si("W"),
            float(request.operating_hours_per_year),
            float(request.tariff_per_kwh),
        )
    missing = tuple(
        category
        for category, value in (
            ("capital", capital),
            ("electricity", electricity),
            ("maintenance", maintenance),
            ("helium_loss", helium),
        )
        if value is None
    )
    annual = (
        electricity + maintenance + helium
        if electricity is not None and maintenance is not None and helium is not None
        else None
    )
    ownership = (
        ownership_cost(capital, annual, request.horizon_years)
        if capital is not None and annual is not None
        else None
    )
    outcome = (
        PackageOutcome(state="available")
        if not missing
        else PackageOutcome(
            state="unavailable",
            reason="Missing supplied cost categories: " + ", ".join(missing),
        )
    )
    return CostStudyResult(
        outcome=outcome,
        model_id=request.model_id,
        model_version=request.model_version,
        currency=request.currency,
        price_year=request.price_year,
        horizon_years=request.horizon_years,
        equipment_power_w=(
            request.equipment_power.to_si("W")
            if request.equipment_power is not None
            else None
        ),
        equipment_power_source=request.equipment_power_source,
        equipment_power_note=request.equipment_power_note,
        operating_hours_per_year=request.operating_hours_per_year,
        tariff_per_kwh=request.tariff_per_kwh,
        line_items=request.line_items,
        capital_total=capital,
        annual_electricity=electricity,
        annual_maintenance=maintenance,
        annual_helium=helium,
        annual_operating_total=annual,
        ownership_total=ownership,
        missing_categories=missing,
    )
