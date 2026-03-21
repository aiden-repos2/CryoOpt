# GLD-006 Independent Derivation

**Derivation revision:** 1
**Governing models:** `SM-CND-001`, `SM-CAP-001`, `SM-NET-001`, `SM-BAL-001`
**Implementation model versions:** `1.0.0`
**Numerical policy:** `NUM-001` version 1

All expected numerical values below were calculated directly from the authored
synthetic inputs. CryoOpt was not used to generate the oracle.

## 1. Domain policy exercised

A tabulated conductivity record covers its closed knot interval. A tabulated
capacity record likewise covers its closed knot interval and PCHIP must reproduce
both endpoint knots exactly. Therefore:

- a requested endpoint equal to the first or last knot is valid;
- a requested point below the first knot or above the last knot is invalid;
- no tolerance expands the scientific domain; and
- no invalid point is clamped or extrapolated.

## 2. Lower-endpoint scenario

The support connects 10 K to 4 K. Its conductivity knots are exactly 4 K and
10 K, both with `k = 0.5 W/(m K)`. Equal endpoint values give a constant
log-log segment with exponent zero:

```text
integral(k dT) = 0.5 (10 - 4) = 3 W/m
Q = (count A / L) integral(k dT)
  = (1)(0.0001 m²)/(1 m) (3 W/m)
  = 0.0003 W.
```

The signed contribution is `boundary-lower: -0.0003 W` and
`stage-lower: +0.0003 W`. The capacity curve knots are `(4 K, 0.001 W)` and
`(10 K, 0.002 W)`. Evaluation at the lower knot gives exactly 0.001 W.

```text
gross heat in     = 0.0003 W
gross heat out    = 0 W
signed balance    = 0.0003 W
capacity required = 0.0003 W
capacity          = 0.001 W
margin            = 0.001 - 0.0003 = 0.0007 W
utilization       = 0.0003 / 0.001 = 0.3
reserve fraction  = 0.0007 / 0.001 = 0.7
```

The margin is positive, so the stage is feasible. No reserve threshold is
configured, so reserve status is `not_configured`. The sole eligible stage has
bottleneck rank 1. The passive residual is 0 W, and its tolerance is
`(1e-12)(0.0003 W) = 3e-16 W`.

## 3. Upper-endpoint scenario

The support connects 20 K to 10 K. Its conductivity knots are exactly 10 K and
20 K, again with `k = 0.5 W/(m K)`:

```text
integral(k dT) = 0.5 (20 - 10) = 5 W/m
Q = (1)(0.0001 m²)/(1 m) (5 W/m)
  = 0.0005 W.
```

The signed contribution is `boundary-upper: -0.0005 W` and
`stage-upper: +0.0005 W`. The capacity curve is the same two-knot relation as
the lower case. Evaluation at its upper 10 K knot gives exactly 0.002 W.

```text
gross heat in     = 0.0005 W
gross heat out    = 0 W
signed balance    = 0.0005 W
capacity required = 0.0005 W
capacity          = 0.002 W
margin            = 0.002 - 0.0005 = 0.0015 W
utilization       = 0.0005 / 0.002 = 0.25
reserve fraction  = 0.0015 / 0.002 = 0.75
```

This stage is also feasible, has `not_configured` reserve status, and has rank 1.
The passive residual is 0 W and the tolerance is
`(1e-12)(0.0005 W) = 5e-16 W`.

## 4. Invalid conductivity case

`invalid_conductivity_outside.json` requests the interval 4–10 K while the
material table covers 4.1–10 K. The stage is exactly 0.1 K below the first
material knot. The strict `SystemDefinition` topology boundary must reject the
project before normalization or analysis. The validation report owns the root
diagnostic:

```text
code: PROJECT_SCHEMA_INVALID
path: /scenarios/0/system
message contains: path outside-support is outside its material domain
```

No conductive value or partial project result is expected.

## 5. Invalid capacity case

`invalid_capacity_outside.json` requests capacity at 4 K while the capacity table
covers 4.1–10 K. The stage is exactly 0.1 K below the first capacity knot. The
strict `ThermalNode` boundary must reject the project before normalization or
analysis. The validation report owns the root diagnostic:

```text
code: PROJECT_SCHEMA_INVALID
path: /scenarios/0/system/nodes/1
message contains: stage temperature is outside the capacity data domain
```

No capacity value, clamped endpoint value, or screening result is expected.

## 6. Ordering, status, and acceptance

Normalized scenario order is `lower-endpoint`, then `upper-endpoint`. Each valid
scenario has one contribution, one capacity result, and one stage balance. Every
valid result is `complete`, `applicable`, `not_assessed`, and `feasible`, with no
diagnostics.

Numerical checks use `rtol = 1e-12` and `atol = 1e-15`. Identifiers,
endpoint signs, statuses, ranks, diagnostic codes, paths, and absence of rejected
scientific results compare exactly. Test tolerances never expand a curve domain.
