# GLD-004 Independent Derivation

**Fixture status:** synthetic and experimental
**Model versions:** `SM-NET-001`, `SM-CND-001`, `SM-RAD-001`,
`SM-CBL-001`, `SM-FIX-001`, `SM-ELC-001`, `SM-CAP-001`, and
`SM-BAL-001` at implementation version `1.0.0`

The prescribed boundary and stage temperatures are 10 K and 4 K. All material
domains include both endpoints, and the total-lift capacity configuration IDs
match exactly. Values below are derived from the authored constants, not from a
CryoOpt result.

## Component heat currents

The support uses constant conductivity:

```text
Q_support = count * A * k * (10 - 4) / L
          = 1 * 1e-4 * 0.1 * 6 / 1
          = 0.000060000000000000 W
```

The two identical cable paths share one two-metre segment:

```text
Q_cable = count * A * k * (10 - 4) / L
        = 2 * 1e-6 * 0.2 * 6 / 2
        = 0.000001200000000000 W
```

Their construction mass and propagation delay are:

```text
m     = 2 * 1 * 1e-6 m^2 * 2 m * 1000 kg/m^3 = 0.004 kg
delay = 2 m / 200000000 m/s                    = 1e-8 s
```

Both radiation surfaces are black, equal in area, and have unit view factor, so
the resistance network reduces to `1 / A = 100 m^-2`. The exact implementation
constant for physical-constants version `0.1.0-draft.1` is
`sigma = 5.6703744191844294e-8 W m^-2 K^-4`:

```text
Q_rad = sigma * (10^4 - 4^4) / 100
      = sigma * 97.44
      = 0.00000552521283405330800736 W
```

The direct loads are:

```text
Q_payload = 0.000100000000000000 W
Q_i2r     = duty * I^2 * R
          = 0.5 * 0.01^2 * 0.4
          = 0.000020000000000000 W
```

Every passive contribution is negative at `ambient-10k` and positive at
`stage-4k`. Each passive two-entry ledger therefore sums to exactly zero.

## Stage ledger and capacity rating

There are no outbound entries at the refrigerated stage:

```text
gross_heat_in
  = 0.000060000000000000
  + 0.000001200000000000
  + 0.00000552521283405330800736
  + 0.000100000000000000
  + 0.000020000000000000
  = 0.00018672521283405330800736 W

signed_balance   = cooling_required = 0.00018672521283405330800736 W
heating_required = 0 W
```

The source basis is total heat lift, so the complete signed balance is compared
to the 0.00025 W capacity:

```text
margin           = 0.00006327478716594669199264 W
utilization      = 0.74690085133621323202944
reserve_fraction = 0.25309914866378676797056
```

The reserve threshold is 0.2, hence reserve status is `meets_reserve`.
The positive margin makes the stage and system `feasible`. This sole eligible
stage receives bottleneck rank 1. Calculation is `complete`, applicability is
`applicable`, evidence is `not_assessed`, and there are no diagnostics.

## Conservation and ordering

The three passive edges close independently. The largest absolute passive ledger
entry is 0.00006 W, so the NUM-001 conservation tolerance is
`1e-12 * 0.00006 = 6e-17 W`; expected residual is exactly 0 W.

Canonical contribution order is:

1. `cable-nominal-segment-001`
2. `control-i2r-electrical-stage-4k`
3. `payload-fixed-fixed`
4. `radiation-nominal-radiation`
5. `support-nominal-conduction`

W-valued and dimensionless assertions use `rtol = 1e-12` and
`atol = 1e-15`. Identifiers, order, statuses, and diagnostics compare exactly.
