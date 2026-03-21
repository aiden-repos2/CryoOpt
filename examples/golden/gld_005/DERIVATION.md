# GLD-005 independent derivation

All loads use direct fixed-power bookkeeping, so no physical kernel is needed to
derive the oracle.

## Cold stage

The two independent loads are `7 W` and `5 W`:

- gross input: `7 + 5 = 12 W`
- gross output: `0 W`
- signed balance, cooling required, and total-lift capacity required: `12 W`
- capacity: `10 W`
- margin: `10 - 12 = -2 W`
- utilization: `12 / 10 = 1.2`
- reserve fraction: `-2 / 10 = -0.2`

The negative unrounded margin is infeasible. The reserve is below the configured
`0.25` threshold.

## Warm stage

The single load is `5 W`:

- gross input, signed balance, cooling required, and capacity required: `5 W`
- gross output: `0 W`
- capacity: `10 W`
- margin: `5 W`
- utilization: `0.5`
- reserve fraction: `0.5`

The warm stage is feasible and meets the `0.25` reserve threshold.

Ranking sorts positive-capacity stages by `(reserve_fraction, stage_id)`, so the
cold stage has rank 1 and the warm stage rank 2. System feasibility inherits the
infeasible cold-stage status. Because the fixture contains no passive edge, the
passive boundary residual and its scale-dependent tolerance are both exactly
zero.
