# GLD-001 / FX-G0-001 Independent Derivation

**Derivation revision:** 1
**Golden fixture ID:** `GLD-001`
**Governing model lineages:** `SM-NET-001`, `SM-CND-001`, `SM-FIX-001`,
`SM-CAP-001`, `SM-BAL-001`
**Card version:** `0.1.0-draft.1` for each lineage
**Model version:** `1.0.0`

The inline material record `synthetic-support-k:1.0.0` declares an inclusive
4–300 K domain. The inline capacity record
`synthetic-4k-total-lift:1.0.0` declares an inclusive 3.5–4.5 K stage-temperature
domain, baseline `synthetic-total-lift-v1`, and no coupled-stage conditions. The
selection declares the same operating-configuration identity. The 4 K operating
point lies inside both ranges, so no extrapolation is needed.

## 1. Conductive heat current

For constant conductivity,

```text
Q_cond = (k A / L) (T_hot - T_cold)
```

Substitution gives:

```text
Q_cond
  = (0.1 W m^-1 K^-1)(0.0001 m^2) / (1 m) * (300 K - 4 K)
  = 0.00296 W
```

The unordered project endpoints are oriented by temperature. The edge therefore
contributes `-0.00296 W` to `ambient` and `+0.00296 W` to `stage-4k`.

## 2. Stage ledger before refrigerator removal

The fixed source `payload-fixed-1` contributes `+0.00104 W` locally to
`stage-4k`. It declares controlled category `payload`, origin kind
`engineering_assumption`, and source note “Synthetic analytical load created for
FX-G0-001.”

```text
gross_heat_in     = 0.00296 W + 0.00104 W = 0.00400 W
gross_heat_out    = 0 W
signed_balance    = 0.00400 W - 0 W       = 0.00400 W
cooling_required  = max(0.00400 W, 0)     = 0.00400 W
heating_required  = max(-0.00400 W, 0)    = 0 W
```

No contribution is omitted or treated as a negative load.

## 3. Cooling capacity check

The capacity record declares `total_heat_lift`, so the signed
balance is the full stage signed balance:

```text
capacity_required = 0.00400 W
capacity          = 0.00500 W
margin            = 0.00500 W - 0.00400 W = 0.00100 W
utilization       = 0.00400 / 0.00500      = 0.8
reserve_fraction  = 0.00100 / 0.00500      = 0.2
```

The explicit reserve threshold is 0.15. Since `0.2 >= 0.15`, reserve status is
`meets_reserve`. Since the unrounded margin is positive, feasibility is
`feasible`. With one eligible refrigerated stage, its bottleneck rank is 1.

## 4. Boundary-inclusive energy check

The passive edge ledger closes independently of external sources:

| Node | Edge contribution |
|---|---:|
| `ambient` | -0.00296 W |
| `stage-4k` | +0.00296 W |
| **Sum** | **0 W** |

At steady prescribed temperatures, the external terms also close:

| External term | Signed power into modeled nodes |
|---|---:|
| Warm reservoir maintaining `ambient` | +0.00296 W |
| Fixed source at `stage-4k` | +0.00104 W |
| Refrigerator removal at `stage-4k` | -0.00400 W |
| **Sum** | **0 W** |

This second table is an audit balance; the warm-reservoir supply and refrigerator
removal are not additional user heat-load contributions.

## 5. Exact expected records

| Observable | Expected value/status |
|---|---|
| Conductive magnitude | 0.00296 W |
| Fixed-source magnitude | 0.00104 W |
| Stage gross input | 0.004 W |
| Stage gross output | 0 W |
| Stage signed balance | 0.004 W |
| Cooling required | 0.004 W |
| Heating required | 0 W |
| Capacity required | 0.004 W |
| Capacity | 0.005 W |
| Margin | 0.001 W |
| Utilization | 0.8 |
| Reserve fraction | 0.2 |
| Reserve status | `meets_reserve` |
| Calculation status | `complete` |
| Applicability status | `applicable` |
| Evidence status before completed model/evidence decisions | `not_assessed` |
| Feasibility status | `feasible` |
| Bottleneck rank | 1 |
| Diagnostics | none |

Stable owning component IDs are `support-1` and `payload-fixed-1`. Their result
contribution IDs are `support-1-conduction` and `payload-fixed-1-fixed`; canonical
ordering is lexicographic by these semantic IDs, so the fixed contribution appears
before support conduction. Schema and implementation must not use declaration
order as a competing authority.

## 6. Numerical acceptance

For binary64 implementation tests, compare W-valued observables with
`rtol = 1e-12` and `atol = 1e-15 W`. Compare dimensionless utilization and reserve
fraction with `rtol = 1e-12` and `atol = 1e-15`. Statuses, the empty diagnostic
set, contribution ordering, units, and identifiers compare exactly. Runtime
feasibility continues to use the unrounded sign of the margin, not these test
tolerances.

The independently authored decimal equations above remain the oracle. A future
test fixture may transcribe them but must not calculate its expected values by
calling CryoOpt.
