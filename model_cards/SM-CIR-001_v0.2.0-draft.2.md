# SM-CIR-001 — Conditional low-temperature circulation

| Field | Value |
|---|---|
| Implemented model version | `1.0.0` |
| Card version | `0.2.0-draft.2` |
| Evidence | `not_assessed` |
| Source | `P3-S02` in the [Phase 3 source register](../docs/science/PHASE3_SOURCE_REGISTER_0.2.0-draft.2.md) |

## Calculation and inputs

For an explicitly frozen heat load `Q` at an authored mixing-chamber temperature,
the selected full model uses

```text
Q = n3_dot (95 T_MXC^2 - 11 T_in^2)
n3_dot,required = Q / (95 T_MXC^2 - 11 T_in^2)
```

`Q` is watts, flow is mol/s, temperatures are kelvin, and both coefficients
have units `J/(mol K^2)`. The separate reduced model is
`Q = beta n3_dot T_MXC^2`; `beta > 0` is supplied with its source, not silently
set to a paper-specific example value. The full model requires a strictly
positive enthalpy factor. Zero load yields zero required flow where the model
remains in domain.

The heat source is either a specified physical load or the selected stage's
physical total; an incremental capacity-accounting amount cannot masquerade as
the latter. A supplied model-applicability temperature domain supports a bounded
result; without it the numerical result is `screening_only`. A reference flow
supports an equality crossing. A separately supplied available-flow limit
supports a conditional pass/fail check; reference flow is not assumed to be
pump capacity.

## Boundary and evidence

This model does not estimate actual pump power, pump-line feasibility, helium
loss or replenishment, or a coupled refrigerator operating point. Flow is not
helium consumption. The 95/11 relation is low-temperature and must not be used
outside a justified applicability domain for hardware decisions. Negative,
nonfinite, noncooling and out-of-domain requests return explicit outcomes, not
clamped answers. The source paper's numerical beta and stress multiplier apply
only to its named scenario.

Unit/inverse, positive-factor, zero-load and domain tests check implementation
behavior. No installation-specific flow or pump validation is recorded here.
