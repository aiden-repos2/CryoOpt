# SM-CND-001 — One-Dimensional Solid Conduction

**Card version:** `0.1.0-draft.1`
**Model version:** `1.0.0`
**Evidence status:** `not_assessed`

**Numerical policy:** `NUM-001`

## Purpose and outputs

Calculate steady, one-dimensional conductive heat current through a uniform
segment with constant geometry. The model returns a nonnegative hot-to-cold heat
current in watts plus model/data provenance and diagnostics. Node-ledger signs
belong to `SM-NET-001`, not this scalar kernel.

## Governing relations

For `T_h > T_c > 0 K`:

```text
Q_dot = (A / L) integral[T_c,T_h] k(T) dT
```

For `N` identical parallel paths, multiply by `N`. For independent parallel
constituents `p`, sum their separately evaluated currents. The constant-property
limit is:

```text
Q_dot = N k A (T_h - T_c) / L
```

This is Fourier conduction integrated over a uniform one-dimensional segment.
`SRC-CND-001` supports the conductivity-integral treatment for temperature-
dependent `k`; `SRC-CND-002` supports the need for cryogenic property identity,
temperature coverage, and cautious use.

## Inputs, units, and domain

| Input | SI unit | Validity rule |
|---|---:|---|
| `hot_temperature_k` | `K` | finite and `> 0` |
| `cold_temperature_k` | `K` | finite and `> 0`; scalar kernel permits equality |
| `length_m` | `m` | finite and `> 0` |
| `area_m2` | `m^2` | finite and `> 0` |
| `path_count` | `1` | positive integer |
| `k(T)` | `W m^-1 K^-1` | finite and `> 0` over the complete closed interval |

The project layer rejects equal-temperature passive edges as ambiguous topology.
The scalar kernel returns exact zero at equal temperatures for analytical testing.
Endpoint order is normalized before this model is called.

## Assumptions and excluded effects

- Steady state, one-dimensional heat flow, constant segment length and area.
- Isotropic effective longitudinal conductivity and isothermal endpoint anchors.
- No contact/Kapitza resistance, internal generation, lateral gradient, radiation,
  gas conduction, convection, or nonideal thermalization.
- A constituent curve represents the exact material grade, treatment, direction,
  purity/RRR where relevant, and operating conditions selected by the caller.
- Series resistances and varying geometry require explicit separate segments; this
  model does not infer them.

## Tabular numerical policy

Positive table knots have strictly increasing `T_i` and positive `k_i`. Between
adjacent knots:

```text
n = ln(k_2 / k_1) / ln(T_2 / T_1)
k(T) = k_1 (T / T_1)^n
```

Each segment is integrated analytically:

```text
n != -1: integral[a,b] k(T)dT
          = (k_1 / T_1^n) (b^(n+1) - a^(n+1)) / (n+1)
n == -1: integral[a,b] k(T)dT = k_1 T_1 ln(b/a)
```

The implementation must use the cancellation-resistant equivalent below for a
subinterval `[a,b]`, where `k_a = k(a)`, `s = n + 1`, and
`exprel(x) = expm1(x)/x` with `exprel(0) = 1`:

```text
r_log = log1p((b - a) / a)
integral[a,b] k(T)dT = k_a a r_log exprel(s r_log)
```

The `s = 0` limit is the logarithmic branch. Integration splits at every
interior knot and uses stable summation. Domains are closed and inclusive. No
endpoint clamp, extrapolation, smoothing, generic fallback material, or automatic
curve merging is permitted. Published analytic correlations are different model
versions/cards; they are not silently sampled into this policy.

## Failure behavior and planned diagnostic codes

| Code | Trigger | Result |
|---|---|---|
| `CND_NONFINITE_INPUT` | Any required numeric value is not finite | Invalid contribution; no heat current |
| `CND_TEMPERATURE_NONPOSITIVE` | Either absolute temperature is `<= 0 K` | Invalid contribution |
| `CND_GEOMETRY_NONPOSITIVE` | Length, area, or count is not positive | Invalid contribution |
| `CND_PROPERTY_TABLE_INVALID` | Duplicate/nonascending knots or nonpositive/nonfinite `k` | Invalid contribution |
| `CND_PROPERTY_OUT_OF_DOMAIN` | `[T_c,T_h]` is not fully covered | Invalid contribution; never clamp/extrapolate |
| `CND_PROJECT_ENDPOINTS_EQUAL` | Equal temperatures occur on a project edge | Project/topology error before kernel evaluation |

Diagnostics must also identify the component, project path, supplied value/unit,
allowed domain, property record/version, and corrective action. A failure is not
converted to zero; only the deliberate scalar equal-temperature limit is zero.

## Uncertainty and applicability

v0.1 performs no uncertainty propagation. Source uncertainty metadata is retained
and missing uncertainty remains unknown. A mathematically valid run using a
schema-complete user curve remains `unreviewed`. Applicability requires full
matching of material identity and conditions, not merely temperature coverage.

## Sources

- `SRC-CND-001`: [Van Dusen, NBS RP178](https://nvlpubs.nist.gov/nistpubs/jres/4/jresv4n6p753_A2b.pdf).
- `SRC-CND-002`: [NIST Cryogenic Technology Resources](https://trc.nist.gov/cryogenics/)
  and its [domain warning](https://trc.nist.gov/cryogenics/calculators/propcomp.html).
- `SYS-SRC-001`: [BIPM SI Brochure](https://doi.org/10.59161/AUEZ1291).
