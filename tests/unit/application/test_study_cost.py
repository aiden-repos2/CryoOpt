"""Cost evaluation distinguishes missing evidence from a supplied zero."""

from cryoopt.application.study_cost import evaluate_cost_study
from cryoopt.contracts.heat_sources import OriginKind
from cryoopt.contracts.quantities import QuantityValue
from cryoopt.contracts.study_cost import CostLineItem, CostRequest


def _line(item_id: str, category: str, amount: float) -> CostLineItem:
    return CostLineItem.model_validate(
        {
            "item_id": item_id,
            "category": category,
            "amount": amount,
            "description": item_id,
            "source_kind": OriginKind.ENGINEERING_ASSUMPTION,
            "source_note": "Scenario estimate",
        }
    )


def test_complete_supplied_costs() -> None:
    request = CostRequest(
        currency="USD",
        price_year=2026,
        horizon_years=5,
        equipment_power=QuantityValue(value=2, unit="kW"),
        equipment_power_source=OriginKind.MEASURED,
        equipment_power_note="Input meter",
        operating_hours_per_year=4000,
        tariff_per_kwh=0.15,
        line_items=(
            _line("machine", "capital", 100_000),
            _line("service", "annual_maintenance", 300),
            _line("helium", "annual_helium_loss", 0),
        ),
    )
    result = evaluate_cost_study(request)
    assert result.outcome.state == "available"
    assert result.annual_electricity == 1200
    assert result.equipment_power_w == 2000
    assert result.operating_hours_per_year == 4000
    assert result.tariff_per_kwh == 0.15
    assert result.annual_operating_total == 1500
    assert result.ownership_total == 107_500
    assert result.missing_categories == ()


def test_missing_costs_are_not_zero() -> None:
    request = CostRequest(currency="USD", price_year=2026, horizon_years=5)
    result = evaluate_cost_study(request)
    assert result.outcome.state == "unavailable"
    assert result.ownership_total is None
    assert result.missing_categories == (
        "capital",
        "electricity",
        "maintenance",
        "helium_loss",
    )
