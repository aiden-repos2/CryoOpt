# Heat load and reserve at 4 K

**Fixture ID:** `FX-G0-001`
**Revision:** 1
**Purpose:** independent pre-implementation oracle for the first single-stage system
**Data class:** deliberately synthetic engineering data

A support conducts 2.96 mW from room temperature to the 4 K stage.
The payload adds 1.04 mW. A stage with 5 mW of cooling power has
1 mW left, or 20% reserve.

The [derivation](DERIVATION.md) gives the independent expected values.

## System definition

| Object | Value |
|---|---|
| Warm boundary | `ambient`, 300 K |
| Refrigerated stage | `stage-4k`, 4 K |
| Conductive support | `support-1`, one constant-property path from `ambient` to `stage-4k` |
| Support conductivity | 0.1 W m⁻¹ K⁻¹, synthetic constant |
| Material record | `synthetic-support-k` version `1.0.0`, valid on inclusive [4 K, 300 K] |
| Support area | 0.0001 m² |
| Support length | 1 m |
| Fixed stage load | `payload-fixed-1`, category `payload`, origin `engineering_assumption`, 0.00104 W |
| Fixed-load source note | Synthetic analytical load created for `FX-G0-001` |
| Cooling capacity | 0.005 W constant at the prescribed operating point |
| Capacity record | `synthetic-4k-total-lift` version `1.0.0`, valid on inclusive [3.5 K, 4.5 K] |
| Capacity basis | `total_heat_lift` |
| Baseline configuration | `synthetic-total-lift-v1` |
| Operating configuration | `synthetic-total-lift-v1` (exact match) |
| Held conditions | no coupled stages; synthetic reference configuration only |
| Reserve threshold | 0.15 |

All values are exact decimal fixture inputs. They are not recommendations,
catalog defaults, or claims about a real material or refrigerator.

## Required outcome

Given the explicit synthetic domains above, the mathematically applicable,
complete result has a 0.004 W stage cooling requirement, 0.001 W margin, 0.8
utilization, 0.2 reserve fraction, `meets_reserve`, and `feasible` status. Its
current evidence status is `not_assessed`. The full derivation and ledger are authoritative in
[`DERIVATION.md`](DERIVATION.md).

The synthetic example files are provided under [CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/).
