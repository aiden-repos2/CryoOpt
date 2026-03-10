# SM-RAD-001 — Two-Surface Diffuse-Gray Radiation

**Card version:** `0.1.0-draft.1`
**Model version:** `1.0.0`
**Evidence status:** `not_assessed`

**Constants record:** `CONST-SI-001@0.1.0-draft.1`

## Purpose and outputs

Calculate net radiative heat current between two opaque, isothermal,
diffuse-gray surfaces that form a closed two-surface enclosure. The scalar
output is a nonnegative hot-to-cold heat current in watts, with provenance,
applicability, and diagnostics.

Each authored surface has a stable identity. A surface may belong to only one
v0.1 enclosure exchange, so the same area cannot be reused in an arbitrary
multi-surface pairwise decomposition.

## Governing relation

For `T_h > T_c > 0 K`:

```text
Q_dot = sigma (T_h^4 - T_c^4) / R_hc

R_hc = (1 - epsilon_h)/(A_h epsilon_h)
     + 1/(A_h F_hc)
     + (1 - epsilon_c)/(A_c epsilon_c)
```

`R_hc` has units `m^-2`. `sigma` is the exact Stefan-Boltzmann relation pinned
by `CONST-SI-001`. For two black surfaces with equal area and `F_hc = 1`, the
relation reduces to `Q_dot = sigma A (T_h^4 - T_c^4)`.

`SRC-RAD-001` supplies the enclosure-radiation foundation. `SRC-RAD-002`
independently states the opaque diffuse-gray/nonparticipating-medium assumptions,
the view-factor bounds, and reciprocity relation.

## Inputs, units, and domain

| Input | SI unit | Validity rule |
|---|---:|---|
| `temperature_a_k`, `temperature_b_k` | `K` | finite and `> 0`; scalar equality returns zero |
| `area_a_m2`, `area_b_m2` | `m^2` | finite and `> 0` |
| `emissivity_a`, `emissivity_b` | `1` | finite and `0 < epsilon <= 1` |
| `view_factor_a_to_b` | `1` | finite and `0 < F_ab <= 1` |
| Surface conditions | structured metadata | compatible with the supplied total hemispherical emissivity |

The input binds surface A to node A and surface B to node B. Reciprocity derives:

```text
F_ba = A_a F_ab / A_b
A_a F_ab = A_b F_ba
```

Both directional factors must lie in `(0,1]`. Analysis determines which surface
is hot; swapping A/B and using the reciprocal factor must not change the result.

## Assumptions and exclusions

- Both surfaces are opaque, diffuse, gray, isothermal, and described by total
  hemispherical emissivity at applicable conditions.
- The intervening medium is nonparticipating; conduction and convection are
  handled elsewhere.
- The geometry is a closed two-surface enclosure. View factors are supplied,
  not inferred by this model.
- Spectral/directional effects, windows, participating gas, specular reflection,
  arbitrary multi-surface radiosity, CAD inference, and MLI layer physics are
  excluded.
- An effective emissivity or measured areal heat leak is a separate empirical
  model, not an alternate input to this equation.

## Numerical policy

- Use the pinned binary64 `sigma` value from the constants record.
- Derive hot/cold orientation from temperature after validating A/B binding and
  reciprocity.
- Return exact zero for equal scalar temperatures; reject an equal-temperature
  project edge at topology validation.
- Evaluate the temperature difference as
  `(T_h - T_c)(T_h + T_c)(T_h^2 + T_c^2)` to avoid cancellation in a direct
  subtraction of fourth powers.
- Evaluate the resistance terms without clamping emissivity or view factor.
- Preserve full precision and apply no absolute value to hide an orientation or
  sign defect.
- Never infer a missing view factor or emissivity, and never extrapolate an
  emissivity record beyond its stated surface/temperature conditions.

## Failure behavior and planned diagnostic codes

| Code | Trigger | Result |
|---|---|---|
| `RAD_NONFINITE_INPUT` | Any required numeric value is not finite | Invalid contribution |
| `RAD_TEMPERATURE_NONPOSITIVE` | Either absolute temperature is `<= 0 K` | Invalid contribution |
| `RAD_AREA_NONPOSITIVE` | Either area is not positive | Invalid contribution |
| `RAD_EMISSIVITY_OUT_OF_RANGE` | Emissivity is outside `(0,1]` | Invalid contribution |
| `RAD_VIEW_FACTOR_OUT_OF_RANGE` | Supplied or reciprocal factor is outside `(0,1]` | Invalid contribution |
| `RAD_RECIPROCITY_FAILED` | Area/factor relation is inconsistent | Invalid contribution |
| `RAD_GEOMETRY_UNSUPPORTED` | Pair is not a closed two-surface enclosure | Invalid contribution |
| `RAD_SOURCE_CONDITIONS_UNSUPPORTED` | Emissivity conditions do not cover the surfaces | Invalid contribution |
| `RAD_DUPLICATE_EXCHANGE` | Declared areas duplicate an owned exchange | Project error before evaluation |

No failing radiation edge contributes a partial or zero load. Diagnostics include
surface and node IDs, supplied values/units, source record, allowed domain, and a
remedy where known.

## Uncertainty and applicability

v0.1 retains emissivity/view-factor uncertainty metadata but performs no
propagation. Missing uncertainty is unknown. Applicability is conditioned on
surface material, finish, oxidation/coating, temperature, quantity type, and
geometry. Room-temperature or spectral emissivity is not silently treated as a
cryogenic total hemispherical value.

## Sources

- `SRC-RAD-001`: [Howell and Siegel, NASA SP-164-VOL-2](https://ntrs.nasa.gov/citations/19690020939).
- `SRC-RAD-002`: [Salazar et al., NASA/AIAA 2016](https://ntrs.nasa.gov/citations/20160006076).
- `SRC-CONST-001`: [NIST 2022 CODATA table](https://physics.nist.gov/cuu/pdf/all.pdf).
- `SYS-SRC-001`: [BIPM SI Brochure](https://doi.org/10.59161/AUEZ1291).
