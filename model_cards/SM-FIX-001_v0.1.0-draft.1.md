# SM-FIX-001 — Fixed and Empirical Local Heat Source

**Card version:** `0.1.0-draft.1`
**Model version:** `1.0.0`
**Evidence status:** `not_assessed`

## Purpose and output

Represent a declared nonnegative heat input deposited at one refrigerated stage.
For one source `s`:

```text
Q_dot_s = P_s
```

The model returns one local contribution in watts with its category, origin,
validity conditions, evidence state, and diagnostics. Stage summation belongs to
`SM-BAL-001`.

This is an explicit bookkeeping model, not a first-principles prediction. Its
scientific credibility comes from the provenance and applicability of each
entered power, not from replacing that value with a literature average.

## Inputs, units, and domain

| Input | Unit | Validity rule |
|---|---:|---|
| `power_w` | `W` | finite and `>= 0` |
| `receiving_stage_id` | `1` | existing refrigerated-stage ID |
| `category` | `1` | nonempty controlled category |
| `origin_kind` | `1` | measured, sourced estimate, or engineering assumption |
| `source_note` | text/reference | identifies the measurement, source, or assumption |
| `validity_conditions` | structured metadata | required for an empirical measurement/estimate |

An empirical value must describe the relevant configuration, operating state,
measurement or estimation method, and conditions. Unknown uncertainty remains
unknown rather than zero.

## Assumptions and exclusions

- The declared power is already time averaged over the analyzed steady operating
  condition unless its source explicitly defines another basis.
- The complete power is deposited at the named stage.
- The same physical mechanism is not also represented by conduction, radiation,
  electrical dissipation, a cable metric, or another fixed source.
- The model does not infer temperature dependence, spatial distribution,
  transients, duty cycle, or causal subsystem behavior.
- A negative value cannot represent refrigeration; cooling is a capacity model.

## Numerical policy

- Preserve the normalized SI binary64 value without rounding.
- Return exact zero for a declared zero source while retaining the contribution
  identity and provenance.
- Do not take an absolute value, substitute a default, or drop a source whose
  metadata is incomplete.
- Preserve deterministic ordering by stable contribution ID during aggregation.

## Failure behavior and planned diagnostic codes

| Code | Trigger | Result |
|---|---|---|
| `FIX_POWER_NONFINITE` | Power is NaN or infinite | Invalid contribution |
| `FIX_POWER_NEGATIVE` | Power is below zero | Invalid contribution |
| `FIX_STAGE_UNKNOWN` | Receiving stage does not resolve | Invalid project before evaluation |
| `FIX_ORIGIN_MISSING` | Category/origin/source note is absent | Invalid contribution |
| `FIX_CONDITIONS_MISSING` | Empirical value lacks required validity conditions | Invalid contribution |
| `FIX_DUPLICATE_MECHANISM` | Another contribution claims the same physical load | Project error; no optimistic subtotal |

No invalid source is silently omitted from the stage. Diagnostics include source
and stage IDs, project path, supplied value/unit, and a correction where known.

## Uncertainty and evidence

v0.1 does not propagate uncertainty. A measurement or estimate may carry source
uncertainty metadata, which survives into the run. An engineering assumption or
otherwise unverified user value yields evidence status `unreviewed`, even when
the arithmetic and project are complete.

## Sources

- `SYS-SRC-001`: [BIPM SI Brochure](https://doi.org/10.59161/AUEZ1291) for the
  watt and all boundary units.
- Per-source measurement, estimate, or assumption provenance is mandatory and is
  intentionally not replaced by a universal literature citation.
