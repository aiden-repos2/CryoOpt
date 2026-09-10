# SM-CST-001 — Supplied-cost accounting

| Field | Value |
|---|---|
| Implemented model version | `1.0.0` |
| Card version | `0.2.0-draft.2` |
| Evidence | `not_assessed` |
| Basis | Supplied cost inputs and SI unit conversion; see the [Phase 3 source register](../docs/science/PHASE3_SOURCE_REGISTER_0.2.0-draft.2.md) |

## Calculation and inputs

The user supplies a currency and price year, ownership horizon, itemized capital,
annual maintenance and actual helium-loss costs, and equipment electrical power,
annual hours and electricity tariff. Each line item and power input carries its
source. For power in watts and tariff per kWh:

```text
annual electricity = power_W * hours_per_year * tariff_per_kWh / 1000
annual operating = annual electricity + annual maintenance + annual helium loss
ownership = capital + horizon_years * annual operating
```

The ownership total is undiscounted and available only when every listed
category is supplied. An explicit zero-valued line item is known zero; an
omitted category is missing. Known subtotals remain visible when the result is
partial. Nonnegative finite inputs and at most one leap year's operating hours
are required.

## Boundary and evidence

This is arithmetic over supplied assumptions, not a market-price model. It does
not infer electrical power from ideal thermodynamics or He-3 circulation, nor
infer purchased helium from circulation. It does not model inflation, discount
rate, future tariffs, maintenance schedules or uncertainty. Comparisons across
currency or price year need an explicit user conversion; no exchange rate is
assumed. A complete sum is still only as applicable as its entered costs.

Hand-calculated subtotal, unit and missing-versus-zero tests check software
behavior. The source values and resulting project-specific costs have not been
independently verified.
