# SM-CNT-001 — Counted Empirical Local Heat Source

**Card version:** `0.1.0-draft.1`
**Model version:** `1.0.0`
**Evidence status:** `not_assessed`

## Calculation and inputs

For identical lines under the supplied measurement or estimate conditions:

```text
Q_dot_total = count * power_per_line_w
```

`power_per_line_w` is finite nonnegative power in watts. `count` is an explicit
positive integer. The source also requires an existing refrigerated receiving
stage, category, origin kind, source note, and nonempty validity conditions.
Authored units and count remain in the source snapshot; calculation uses SI.

This is supplied-load bookkeeping. CryoOpt does not calculate a material property,
infer temperature dependence, or test free-text conditions against the system.
The researcher must confirm that all counted lines share the supplied conditions.

## Assumptions and exclusions

- Power per line is already time averaged for the stated operating condition.
- All counted power is deposited on the named stage, exactly once.
- A stage-specific measurement at another intercept requires a separate source.
- The measured load replaces the corresponding conduction or other modeled load.
  Differently identified inputs cannot prove that a physical load is distinct.
- Count does not follow a cable assembly automatically, supply channel capacity,
  or imply cable mass, RF attenuation, geometry, or electrical dissipation.
- No extrapolation, fitting, uncertainty propagation, or duty scaling is performed.

## Numerical and failure behavior

One binary64 multiplication produces one local contribution and ledger entry.
Zero per-line power produces zero heat while retaining count and provenance.

| Diagnostic | Trigger | Result |
|---|---|---|
| `CNT_POWER_NONFINITE` | Per-line power is nonfinite | Invalid contribution |
| `CNT_POWER_NEGATIVE` | Per-line power is negative | Invalid contribution |
| `CNT_COUNT_INVALID` | Count is not a positive integer | Invalid contribution |
| `CNT_TOTAL_NONFINITE` | Multiplication cannot produce finite power | Invalid contribution |

Boundary contracts reject wrong dimensions, absent fields, invalid counts, missing
conditions, and invalid receiving stages before evaluation. Domain-kernel checks
protect direct callers as well. An invalid contribution contains no heat value;
dependent stage totals remain incomplete.

## Verification and sources

Analytical tests check multiplication, zero, count validation, nonfinite/negative
power, overflow, and stage deposition. Integration tests check units, fingerprints,
source retention, capacity accounting, run persistence, and both project versions.

The watt follows the [BIPM SI Brochure](https://doi.org/10.59161/AUEZ1291).
Measurement or estimate evidence is supplied per source; there is no universal
cable heat-leak reference.
