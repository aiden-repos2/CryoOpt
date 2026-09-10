# SM-ENV-001 — Conditional stage-temperature envelope

| Field | Value |
|---|---|
| Implemented model version | `1.0.0` |
| Card version | `0.2.0-draft.2` |
| Evidence | `not_assessed` |
| Source | `P3-S02` in the [Phase 3 source register](../docs/science/PHASE3_SOURCE_REGISTER_0.2.0-draft.2.md) |
| Dependencies | `SM-QUB-001`, optionally `SM-CIR-001` |

## Calculation and inputs

The user chooses a finite stage-temperature study interval and at least one
named hard constraint: qubit population, readout occupation or available
circulation. The model intersects each calculable bound with the study interval
and any supplied circulation-applicability interval. It reports the resulting
lower/upper limits, binding constraints, and each requested check separately.
An available-flow constraint can create a lower temperature bound; mapped
equilibrium budgets can create upper bounds.

States remain distinct: feasible, empty, unavailable and out of domain. A
requested but missing limit makes the intersection unavailable, not passed.
A measured device temperature supports a point check only and cannot bound a
future stage-temperature interval. The result notes when a branch has no upper
bound from enabled physics even though the user-selected study interval is
finite. Disabled constraints are excluded rather than treated as satisfied.

## Boundary and evidence

The heat load is frozen during the analytic envelope. This is not a coupled
temperature/load solver, a continuous guarantee over changed operating cases,
or a pump-qualification calculation. A numerical interval does not prove the
stage can reach every temperature inside it. The implementation labels a full
envelope `applicable` only with the separately sourced circulation domain used
by its enabled circulation constraint; otherwise it is `screening_only`.

Analytical intersection, binding, empty and missing-input tests check software
behavior. No external refrigerator envelope has been validated for this card.
