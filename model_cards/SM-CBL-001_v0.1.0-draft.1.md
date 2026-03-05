# SM-CBL-001 — Segmented Cryogenic Cable Assembly

**Card version:** `0.1.0-draft.1`
**Model version:** `1.0.0`
**Evidence status:** `not_assessed`

**Delegated models:** `SM-CND-001`, applicable `SM-ELC-001` relations
**Constants record:** `CONST-SI-001@0.1.0-draft.1`

## Purpose and outputs

Represent a bundle of physically identical cables as explicit segments between
ordered thermal anchors. The model returns one conductive edge contribution per
adjacent anchor pair and, when source data is applicable, optional total mass,
reference-condition attenuation, propagation delay, and RF trade values.

The model compares a user-selected construction. It does not choose a cable or
claim that records with similar generic names describe the same product.

## Governing relations

For segment `j` and constituent `p`:

```text
Q_dot_j = N_cables sum_p [n_p A_p/L_j
                          integral[T_cold,j,T_hot,j] k_p(T) dT]

mass = N_cables sum_j sum_p (n_p rho_p A_p L_j)
delay = sum_j (L_j / v_p,j)
L_total_dB = sum_j (alpha_ref,j L_j)
```

`n_p` counts identical subconstituents within one cable, such as multiple wires;
`A_p` is one subconstituent's longitudinal cross-sectional area. The conduction
integral and table policy are entirely owned by `SM-CND-001`. RF input/output/loss
bookkeeping, when requested, is owned by `SM-ELC-001` and is not deposited as heat.

## Inputs, units, and domain

| Input | Unit | Validity rule |
|---|---:|---|
| Cable count `N_cables` | `1` | positive integer |
| Ordered anchors | IDs and `m` | at least two; positions strictly increase |
| Anchor temperatures | `K` | finite, `> 0`, and strictly decrease warm-to-cold |
| Segment length `L_j` | `m` | finite and `> 0` |
| Constituent count `n_p` | `1` | positive integer |
| Constituent area `A_p` | `m^2` | finite and `> 0` |
| Conductivity `k_p(T)` | `W m^-1 K^-1` | valid over every segment interval |
| Density `rho_p` | `kg m^-3` | finite and `> 0` when mass is requested |
| Direct phase velocity `v_p,j` | `m s^-1` | finite and `> 0` when delay is requested |
| Velocity factor `v_f,j` | `1` | alternative to direct velocity; `0 < v_f <= 1`, with `v_p = v_f c` |
| Linear attenuation `alpha_ref,j` | `dB m^-1` | finite and `>= 0` at declared conditions |

Every constituent and optional electrical metric identifies the exact product or
construction revision, geometry, source conditions, and provenance. Direct phase
velocity and velocity factor are mutually exclusive authorities.

## Assumptions and exclusions

- Every anchor is ideal: the complete cable cross-section reaches the named stage
  temperature at that position.
- Each segment has constant longitudinal geometry and constituents that are in
  local equilibrium at both endpoints.
- Constituents conduct in parallel. Contact resistance, imperfect thermalization,
  braiding/contact topology, connector/joint heat flow, and distributed internal
  heating are excluded unless explicitly covered by another applicable model.
- Reference attenuation is evaluated only at its declared frequency,
  temperature, power, geometry, and test conditions. It is not integrated along a
  thermal gradient.
- Mass includes only listed constituents; omitted plating, braid, jacket,
  connectors, and thermalization hardware remain visible omissions.
- Propagation delay is a reference-condition estimate, not a dispersive RF solver.

## Numerical and applicability policy

- Material evaluation and no-extrapolation behavior delegate to `SM-CND-001`.
- Compute every constituent separately, retain its identity, then use stable
  summation for segment and assembly totals.
- Every adjacent anchor pair creates exactly one segment; no heat-allocation
  fractions approximate an intercept.
- Optional mass, delay, and attenuation fail independently. Their unavailability
  does not invalidate a complete thermal result.
- A missing/invalid constituent required for heat conduction invalidates the
  segment contribution and dependent stage results; it is never omitted.
- Use `c` only from the pinned constants record. Do not substitute a generic
  velocity factor, conductivity, density, or attenuation.
- Full precision is retained; rounding is presentation-only.

## Failure behavior and planned diagnostic codes

| Code | Trigger | Result |
|---|---|---|
| `CBL_COUNT_INVALID` | Cable or constituent count is not a positive integer | Invalid affected result |
| `CBL_ANCHOR_ORDER_INVALID` | Position is not increasing or temperature is not strictly decreasing | Invalid cable topology |
| `CBL_SEGMENT_GEOMETRY_INVALID` | Length or required area is nonpositive/nonfinite | Invalid segment contribution |
| `CBL_CONSTITUENT_INCOMPLETE` | A required longitudinal constituent lacks geometry/property mapping | Invalid segment contribution |
| `CBL_PROPERTY_OUT_OF_DOMAIN` | A constituent property does not cover a segment interval | Invalid segment contribution; no extrapolation |
| `CBL_PRODUCT_DATA_MISMATCH` | Thermal/electrical records describe incompatible products or constructions | Invalid affected result or unavailable optional metric |
| `CBL_OPTIONAL_METRIC_UNAVAILABLE` | Density, velocity, or attenuation is absent/inapplicable | Optional value is null with diagnostic |
| `CBL_VELOCITY_AUTHORITY_INVALID` | Direct velocity and factor conflict or selected value is out of range | Delay unavailable |
| `CBL_OMISSION_UNDECLARED` | Construction leaves a known constituent/hardware scope ambiguous | Evidence/applicability failure |

Diagnostics identify the cable, segment/constituent, source record/version,
supplied condition, applicable domain, and corrective action.

## Uncertainty and evidence

v0.1 preserves source uncertainty and tolerances but performs no propagation.
Thermal and electrical evidence are assessed separately because they may come from
different tests. A schema-complete user construction may calculate as
`unreviewed`; a shared generic label such as “UT-085-SS” is not sufficient to
establish applicability.

## Sources

- `SRC-CND-001`: [Van Dusen, NBS RP178](https://nvlpubs.nist.gov/nistpubs/jres/4/jresv4n6p753_A2b.pdf).
- `SRC-CND-002`: [NIST Cryogenic Technology Resources](https://trc.nist.gov/cryogenics/).
- `SRC-LOG-001`: [NIST SP 811 power-level relation](https://www.nist.gov/pml/special-publication-811/nist-guide-si-chapter-8).
- `SRC-CBL-001`: [FAA, Avionics System Design for High Energy Fields](https://ntrs.nasa.gov/citations/19880019535).
- `SRC-CBL-002`: [DLA MIL-DTL-17 official record](https://quicksearch.dla.mil/qaDocDetails.aspx?ident_number=940).
- `SRC-CONST-001`: [NIST 2022 CODATA table](https://physics.nist.gov/cuu/pdf/all.pdf).
