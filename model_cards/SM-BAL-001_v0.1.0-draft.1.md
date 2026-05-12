# SM-BAL-001 — Stage balance and capacity accounting

| Field | Value |
|---|---|
| Model ID | `SM-BAL-001` |
| Card version | `0.1.0-draft.1` |
| Model version | `1.0.0` |
| Evidence state | `not_assessed` |

## Claim and boundary

This model aggregates typed contribution records into a conserved stage ledger
and derives cooling/heating demand, basis-specific capacity demand, margin,
utilization, reserve, feasibility, and bottleneck status. It rates a prescribed
operating point; it does not solve an operating temperature or certify equipment.

Energy conservation is the sourced physical basis. The definitions of capacity
basis, reserve, feasibility labels, eligibility, and bottleneck are CryoOpt
engineering policy. They must not be presented as universal thermodynamic laws or
manufacturer guarantees.

## Stage ledger

For refrigerated stage `i`, using valid records from `SM-NET-001`:

`Q_in,i = sum(local sources) + sum(incoming path magnitudes)`

`Q_out,i = sum(outgoing path magnitudes)`

`Q_signed,i = Q_in,i - Q_out,i`

`Q_cooling_required,i = max(Q_signed,i, 0)`

`Q_heating_required,i = max(-Q_signed,i, 0)`.

In floating-point evaluation, compute the signed value from the original signed
entries using `math.fsum`, not by subtracting separately rounded gross totals.
Near cancellation, those displayed gross totals can appear equal while a small
signed residual remains.

The complete system edge ledger includes boundary reservoirs. Passive edge
entries must cancel globally. Sources, refrigerator removal, and explicit heaters
remain separately identifiable external terms.

## Capacity-basis comparison

For a `total_heat_lift` capacity record:

`Q_capacity_signed,i = Q_signed,i`.

For an `incremental_external_load` record:

`Q_capacity_signed,i = sum(L_r,i for records classified incremental_external)`.

Every signed contribution entering that stage ledger must be classified exactly
once as `incremental_external` or `included_in_source_baseline`. Missing,
duplicate, or conflicting classification invalidates the comparison.

For either basis:

`Q_capacity_required,i = max(Q_capacity_signed,i, 0)`.

With complete applicable capacity `C_i > 0` and no full-ledger heating required:

`M_i = C_i - Q_capacity_required,i`

`U_i = Q_capacity_required,i / C_i`

`R_i = M_i / C_i`.

Runtime feasibility uses the unrounded sign of `M_i`. A configured reserve
threshold in `[0, 1)` affects only `reserve_status`; falling below reserve is not
thermal infeasibility.

## Status rules

- Any invalid required contribution preserves known input/output subtotals but
  makes complete totals and all dependent stage metrics unavailable.
- `Q_heating_required,i > 0` yields `heating_required`; margin, utilization,
  reserve, and bottleneck rank are unavailable until an explicit modeled heater
  closes the balance.
- With `C_i = 0` and positive capacity-required load, margin is negative,
  feasibility is `infeasible`, and utilization/reserve are undefined.
- With `C_i = 0` and zero capacity-required load, margin is zero, feasibility is
  `indeterminate_zero_capacity`, utilization/reserve are undefined, and the stage
  is not ranked.
- A mismatched one-dimensional capacity slice is `screening_only`; a screening
  margin may be shown, but system feasibility is unavailable.
- System feasibility is available only when every refrigerated stage required by
  the scenario is complete and has applicable capacity data.
- Without a user threshold, numerical reserve may be reported for positive
  capacity while reserve status is `not_configured`.
- The primary bottleneck is the eligible stage with positive capacity and the
  smallest reserve fraction. Incomplete, screening-only, heating-required, and
  zero-capacity stages are excluded with reasons.

## Assumptions and exclusions

- Steady state, prescribed temperatures, and lumped isothermal nodes
  (`A-001`–`A-003`).
- All declared required physical paths and sources are represented once.
- Capacity comparison uses the exact basis and baseline owned by the selected
  source record.
- v0.1 does not infer refrigerator baseline parasitics or coupled stage capacity.
- No uncertainty propagation, safety factor, reserve default, optimizer penalty,
  or automatic repair is introduced.

## Units and numerical policy

Every heat, capacity, and margin value is watt in the normalized model, following
`SYS-SRC-001`. Utilization and reserve fraction are dimensionless. Aggregation
uses canonical semantic ordering and Python `math.fsum`. Analytical tests compare
against independently authored `decimal.Decimal` oracles, including mixed-scale
and cancellation-sensitive cases. Full internal precision is retained; display
rounding and test tolerance cannot change runtime classification.

## Diagnostics and failure behavior

Failures identify the owning stage and contribution. They include invalid or
missing required contributions, absent/inapplicable capacity, capacity-basis or
baseline mismatch, unclassified incremental entries, duplicate ownership,
nonfinite values, conservation failure, and undefined metrics presented as
available. Invalid dependencies remain visible rather than becoming zero.

## Uncertainty

v0.1 is nominal and deterministic. Source uncertainty metadata is preserved but
not combined. Scenario spread is a scenario range, not a confidence interval.

## Source boundary

- `SYS-SRC-001` establishes SI quantities and units.
- `SYS-SRC-002` supports conservation of energy.
- `CRYOOPT-SYS-001` owns every accounting definition and status rule above.

This card consumes the selected system's contributions and capacity record. It
does not select a generic literature load or cooling curve and cannot upgrade
unreviewed user data to verified or validated evidence.
