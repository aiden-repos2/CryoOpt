# SM-NET-001 — Prescribed-temperature thermal network

| Field | Value |
|---|---|
| Model ID | `SM-NET-001` |
| Card version | `0.1.0-draft.1` |
| Planned implementation model version | `1.0.0` |
| Evidence state | `not_assessed` |

## Claim and boundary

This model converts an already evaluated set of nonnegative passive heat-current
magnitudes and nonnegative local heat sources into a directed, boundary-inclusive
node ledger at prescribed temperatures. It establishes topology, ownership, and
signs. It does not calculate a path's heat-transfer magnitude, solve node
temperatures, or infer an omitted path.

The first law of thermodynamics supports conservation of energy. The particular
node roles, endpoint-orientation rule, contribution identity, and diagnostic
behavior below are CryoOpt accounting policy, not externally measured physics.

## Inputs and outputs

Inputs use normalized SI values:

- nodes with unique IDs, roles, and finite prescribed temperatures `T_i > 0 K`;
- passive paths with unique IDs, two distinct node references, and a result from
  its selected mechanism model;
- local sources with unique IDs, one refrigerated-stage target, and a result from
  its selected source model.

For each valid path, the model emits its hot and cold node IDs, nonnegative heat
current in watts, and two signed ledger entries. For each local source, it emits
one positive ledger entry. Invalid declared contributions remain present with
diagnostics; they are never converted to zero or silently dropped.

## Governing relations

For a passive path `e` between nodes `a` and `b`, analysis derives:

`h = arg max(T_a, T_b)`, `c = arg min(T_a, T_b)`.

Given the mechanism result `Q_e >= 0`, the node entries are:

`L_e,h = -Q_e` and `L_e,c = +Q_e`.

For a local source `s` at node `i`:

`L_s,i = +Q_s`, with `Q_s >= 0`.

Every valid passive path therefore satisfies:

`L_e,h + L_e,c = 0`.

Summing only passive-path entries across every modeled node, including boundary
reservoirs, must yield zero within the reconciliation tolerance defined by the
applicable validation artifact. Sources, refrigerator removal, and any modeled
heater are external terms and are reported separately by `SM-BAL-001`.

## Assumptions and exclusions

- Steady state and prescribed temperatures (`A-001`, `A-002`).
- Each node is lumped and isothermal (`A-003`).
- Passive mechanism kernels determine heat-current magnitude and applicability.
- Project endpoints are unordered; their input order cannot change physics.
- Equal-temperature passive project paths are rejected as ambiguous topology,
  although a scalar mechanism kernel may use equal temperatures as an
  analytical zero-current case.
- A thermal intercept is an explicit node splitting one physical path into
  adjacent segments; no allocation fraction is inferred.
- No contact resistance, storage, transient flow, or equilibrium-temperature
  solve is introduced by this model.

## Units, domain, and numerical policy

Temperature is kelvin and heat current is watt in the normalized model. Unit
meanings follow `SYS-SRC-001`. All values must be finite. Stable semantic IDs and
deterministic ordering are CryoOpt reproducibility policy; summation is owned by
`SM-BAL-001`. No rounding occurs before presentation.

## Diagnostics and failure behavior

The affected path or source is invalid for duplicate/dangling IDs, identical
endpoints, equal endpoint temperature, a negative or nonfinite mechanism result,
or conflicting ownership of the same physical heat path. A mechanism-level
out-of-domain result stays an invalid contribution. Dependent balances become
incomplete under `SM-BAL-001`, while independently valid contributions remain
inspectable.

## Uncertainty

v0.1 performs no uncertainty propagation. Contribution uncertainty metadata is
preserved for later reporting. Unknown uncertainty is not treated as zero.

## Source boundary

- `SYS-SRC-001` establishes the SI quantities and units.
- `SYS-SRC-002` supports energy conservation as the physical basis for the
  steady-state ledger.
- `CRYOOPT-SYS-001` owns the topology, sign, boundary, and failure policies.

No refrigerator, material, cable, or literature benchmark data is selected by
this card. Those data must describe the analyzed system and pass their own
applicability and provenance checks.
