# SM-QUB-001 — Conditional device equilibrium

| Field | Value |
|---|---|
| Implemented model version | `1.0.0` |
| Card version | `0.2.0-draft.2` |
| Evidence | `not_assessed` |
| Source | `P3-S02` in the [Phase 3 source register](../docs/science/PHASE3_SOURCE_REGISTER_0.2.0-draft.2.md) |
| Constants | [`CONST-SI-001@0.2.0-draft.1`](../docs/science/PHYSICAL_CONSTANTS_0.2.0-draft.1.md) |

## Calculation and inputs

The researcher supplies separate qubit and readout frequencies and temperatures.
A temperature may be measured, set equal to a named stage, or mapped by
`T_device = max(T_stage + offset, floor)` with explicitly supplied nonnegative
offset and floor. The qubit and readout choices are independent. For linear
frequency `f > 0` and device temperature `T >= 0 K`, the model computes

```text
p_excited = 1 / (1 + exp(h f_q / (k_B T_q)))
n_readout = 1 / (exp(h f_r / (k_B T_r)) - 1)
```

At `T = 0 K`, both are defined by their zero limit. Optional budgets must obey
`0 < p_max < 0.5` or `n_max > 0`. Their inverse device-temperature limits are

```text
T_q,max = h f_q / (k_B ln((1 - p_max) / p_max))
T_r,max = h f_r / (k_B ln(1 + 1/n_max))
```

The implementation evaluates stable small/large-exponent branches and rejects
nonfinite or invalid results. An offset/floor map can translate a device limit
to a conditional stage limit. A measured device temperature permits a point
check, not an inverse prediction for a changed stage.

## Boundary and evidence

These are ideal equilibrium quantities for authored temperatures, not measured
effective temperature, qubit coherence, gate error, readout fidelity or a
thermal-contact model. A stage temperature remains a prescribed input; the
model does not solve how new hardware changes it. The source paper's example
offsets and floors are not defaults. Missing or invalid requested inputs leave
the study unavailable or failed rather than silently assuming identity.

Analytic forward/inverse, unit-equivalence, zero-temperature and invalid-input
tests support software behavior. No device-specific experimental calibration is supplied.
