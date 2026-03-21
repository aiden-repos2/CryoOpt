# GLD-010 Independent Capacity-Basis Derivation

**Golden fixture ID:** `GLD-010`
**Derivation revision:** 1
**Models:** `SM-FIX-001`, `SM-CAP-001`, `SM-BAL-001`, `SM-NET-001`

All values below were derived from the declared decimal inputs, independently
of CryoOpt. The disconnected boundary satisfies the system topology contract but
has no thermal edge, so the passive-edge residual and tolerance are both zero.

## 1. Common full stage ledger

The source-baseline load is 0.003 W. Reference scenarios add 0.002 W; payload-plus
scenarios add 0.0025 W.

```text
reference gross heat in = 0.003 + 0.002  = 0.005 W
variant gross heat in   = 0.003 + 0.0025 = 0.0055 W
gross heat out          = 0 W
signed balance          = gross heat in - gross heat out
cooling required        = signed balance
heating required        = 0 W
```

Thus both capacity-basis families retain the same 5.0 mW and 5.5 mW full
ledgers. Neither family removes the baseline contribution from the source
ledger.

## 2. Total-heat-lift rating

The total-lift capacity is 0.006 W. Its signed load is the complete
signed ledger.

| Quantity | Reference | Payload plus |
|---|---:|---:|
| Signed load / required cooling | 0.005 W | 0.0055 W |
| Capacity | 0.006 W | 0.006 W |
| Margin | 0.001 W | 0.0005 W |
| Utilization | 5/6 | 11/12 |
| Reserve fraction | 1/6 | 1/12 |

At reserve threshold 0.1, the reference meets reserve because `1/6 > 0.1`.
The payload-plus case is below reserve because `1/12 < 0.1`. Both margins are
positive, so both cases remain thermally feasible.

## 3. Incremental-load rating

The incremental record includes the 0.003 W baseline-parasitic source in its
source baseline and classifies only the payload as incremental external load.
The applicable incremental capacity is 0.003 W.

| Quantity | Reference | Payload plus |
|---|---:|---:|
| Full signed ledger | 0.005 W | 0.0055 W |
| Signed load / required cooling | 0.002 W | 0.0025 W |
| Capacity | 0.003 W | 0.003 W |
| Margin | 0.001 W | 0.0005 W |
| Utilization | 2/3 | 5/6 |
| Reserve fraction | 1/3 | 1/6 |

Both reserves exceed 0.1 and both margins are positive. The full thermal ledger
does not change; only the basis-specific capacity check changes.

## 4. Status and ordering oracle

Every scenario is `complete`, `applicable`, `not_assessed`, and `feasible`.
Each single stage has bottleneck rank 1 and is the system primary bottleneck.
All diagnostic collections are empty. Contributions order lexically as:

```text
baseline-parasitic-fixed
payload-fixed
```

The boundary residual is 0 W and its conservation tolerance is 0 W.

## 5. Expected scenario differences

The two pairs of scenarios share a common payload change of +0.0005 W.

| Metric | Total absolute / relative delta | Incremental absolute / relative delta |
|---|---:|---:|
| Signed balance | +0.0005 W / +0.1 | +0.0005 W / +0.1 |
| Cooling required | +0.0005 W / +0.1 | +0.0005 W / +0.1 |
| Capacity required | +0.0005 W / +0.1 | +0.0005 W / +0.25 |
| Capacity | 0 W / 0 | 0 W / 0 |
| Margin | -0.0005 W / -0.5 | -0.0005 W / -0.5 |
| Utilization | +1/12 / +0.1 | +1/6 / +0.25 |
| Reserve fraction | -1/12 / -0.5 | -1/6 / -0.5 |

Both within-basis results are `complete`, all cells are available, rows and cells
use canonical lexical ordering, and diagnostics are empty.

CryoOpt permits alternate capacity records only when each shared stage retains
the same declared capacity basis. Comparing the incremental reference against
the total-lift reference baseline therefore fails before metric rows:

```text
status = failed
metrics           = empty
code              = COMPARISON_INCOMPATIBLE_RUN
path              = /outcomes/incremental-a-reference/basis
object_id         = incremental-a-reference
differing_fields  = [capacity_basis[stage-4k]]
```

The failed calculation still retains both immutable source outcomes. Their stage
records remain explicitly `incremental_external_load` and `total_heat_lift`, so
the reason for incompatibility remains inspectable.

## 6. Missing-classification rejection

Incremental accounting is exhaustive. If the `payload` entry is removed from
`incremental-a-reference`, the system still contains both source owners but the
capacity selection classifies only `baseline-parasitic`. Strict project
validation must stop before normalization or analysis with:

```text
validation status = invalid
code              = PROJECT_SCHEMA_INVALID
path              = /scenarios/2/system
message           = Value error, stage stage-4k must classify every contribution owner exactly once
snapshot          = unavailable
input fingerprint = unavailable
```

No partial capacity check or fallback classification is permitted.

## 7. Numerical acceptance

W-valued and dimensionless values use `rtol = 1e-12` and `atol = 1e-15`.
Identifiers, bases, classifications, statuses, diagnostics, and ordering compare
exactly. Expected values in this document are the oracle; they are not generated
from CryoOpt output.
