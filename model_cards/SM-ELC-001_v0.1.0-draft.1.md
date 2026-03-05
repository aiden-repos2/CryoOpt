# SM-ELC-001 — Electrical Dissipation and Reference RF Bookkeeping

**Card version:** `0.1.0-draft.1`
**Model version:** `1.0.0`
**Evidence status:** `not_assessed`

## Purpose and outputs

Calculate simple duty-averaged DC or measured real-power heat deposition, and
separately calculate optional reference-condition RF attenuation and power
bookkeeping. The RF outputs never become thermal contributions in v0.1.

## Governing relations

A component selects exactly one thermal power authority:

```text
dc_i2r:               P = d I^2 R
dc_vi:                P = d V I
measured_real_power:  P = P_measured
stage deposition:     Q_dot_i = f_i P, with sum(f_i) = 1
```

`P_measured` is already time averaged; applying `d` again is prohibited.
`SRC-ELC-001` states `V = I R` and `P = I V = I² R` for a resistor.

For an applicable reference-condition cable trade case:

```text
L_total_dB = sum(alpha_j_dB_per_m L_j)
P_out = P_in 10^(-L_total_dB / 10)
P_lost = P_in - P_out
```

The last relation follows from the power-level definition in `SRC-LOG-001`.

## Inputs, units, and domain

| Input | SI/display unit | Validity rule |
|---|---:|---|
| Duty factor `d` | `1` | finite and `0 <= d <= 1` |
| DC current magnitude `I` | `A` | finite and `>= 0` |
| DC voltage magnitude `V` | `V` | finite and `>= 0` |
| Resistance `R` | `ohm` | finite and `>= 0`, applicable at the operating condition |
| Measured average power | `W` | finite and `>= 0` |
| Deposition fraction `f_i` | `1` | finite and `>= 0`; all fractions sum to one |
| Linear attenuation `alpha_j` | `dB m^-1` | finite and `>= 0` at the declared reference conditions |
| Segment length `L_j` | `m` | finite and `> 0` |
| RF input power `P_in` | `W` | optional, finite and `>= 0` |

Voltage and current in `dc_vi` are simultaneous on-state DC values. Resistance in
`dc_i2r` describes the dissipating element under the stated temperature/current
condition. Generic AC power and inferred power factor are outside this model.

## Assumptions and exclusions

- The duty cycle is a steady analysis average and is independent of the selected
  on-state power value.
- User-supplied fractions completely describe where the DC/measured power heats;
  CryoOpt does not infer spatial deposition.
- RF attenuation values describe the same product, geometry, frequency,
  temperature, and other source conditions as the trade case.
- RF loss is informative only. v0.1 does not infer distributed RF heating, noise
  temperature, mismatch, reflections, nonlinear response, or temperature-gradient
  attenuation.
- Connector/joint losses are excluded unless explicitly represented by applicable
  sourced reference-condition records.

## Numerical policy

- Use canonical ordering and `math.fsum` for deposition fractions and segment
  attenuation.
- Allocation acceptance is `abs(fsum(f_i) - 1) <= 1e-12`; values within tolerance
  are accepted unchanged and are never renormalized. Validated promotion still
  requires checking this policy against the model.
- Preserve full precision; never round attenuation before calculating `P_out`.
- For `x = L_total_dB ln(10)/10`, evaluate `P_out = P_in exp(-x)` and
  `P_lost = P_in[-expm1(-x)]`. This is algebraically equivalent to the governing
  relation and avoids cancellation for small losses.
- Do not extrapolate attenuation in frequency, temperature, power, or geometry.
- Never clamp `P_out` or `P_lost`; a value outside its mathematical range is an
  internal numerical defect.
- Zero duty, current, voltage, resistance, measured power, attenuation, or input
  power produces the corresponding exact physical limit when otherwise valid.

## Failure behavior and planned diagnostic codes

| Code | Trigger | Result |
|---|---|---|
| `ELC_POWER_AUTHORITY_COUNT` | Zero or multiple thermal formulations selected | Invalid contribution |
| `ELC_NONFINITE_INPUT` | Any selected numeric input is not finite | Invalid selected metric/contribution |
| `ELC_INPUT_OUT_OF_RANGE` | Duty, magnitude, resistance, fraction, attenuation, or length violates its domain | Invalid selected metric/contribution |
| `ELC_DEPOSITION_SUM_INVALID` | Fractions do not sum to one within applicable tolerance | Invalid thermal contribution; no renormalization |
| `ELC_MEASURED_DUTY_DUPLICATION` | Duty factor is applied to measured average power | Invalid/double-counting error |
| `ELC_SOURCE_CONDITIONS_UNSUPPORTED` | Resistance or attenuation does not cover stated conditions | Required thermal result invalid or optional RF metric unavailable, as applicable |
| `ELC_RF_HEAT_ALLOCATION_UNSUPPORTED` | RF loss is requested as deposited heat | Rejected in v0.1 |

Optional RF unavailability does not invalidate an otherwise complete thermal
budget. A required DC power failure does. Diagnostics name the component, input
path, condition mismatch, source record/version, and remedy.

## Uncertainty and evidence

v0.1 retains measurement/manufacturer uncertainty but does not propagate it.
Missing uncertainty is unknown. Data at unmatched reference conditions is
unavailable rather than treated as uncertain-but-valid. User-supplied resistance,
power, allocation, or attenuation remains `unreviewed`.

## Sources

- `SRC-ELC-001`: [NASA Glenn, Ohm's Law](https://www.grc.nasa.gov/www/k-12/airplane/ohms.html).
- `SRC-LOG-001`: [NIST SP 811, section 8.7](https://www.nist.gov/pml/special-publication-811/nist-guide-si-chapter-8).
- `SYS-SRC-001`: [BIPM SI Brochure](https://doi.org/10.59161/AUEZ1291).
