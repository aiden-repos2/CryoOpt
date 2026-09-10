# Sources for optional studies

**Register ID:** `SRC-REG-P3`

**Version:** `0.2.0-draft.2`

These sources describe the models used in optional studies and their limits.
This register supplements the original
[`SOURCE_REGISTER.md`](SOURCE_REGISTER.md) and
[`SYSTEM_SOURCE_REGISTER.md`](SYSTEM_SOURCE_REGISTER.md). A source supports only
the claim named below. The supplied papers and underlying datasets are not
redistributed with CryoOpt.

## Research

### `P3-S01` · measured refrigerator response and model selection

- **Citation:** *Evidence-Gated Thermal Model
  Selection for Quantum-Computing Refrigeration*.
- **Use:** Plate and mixing-chamber response families, temperature-space fitting,
  source-configuration boundaries, and the distinction between a narrow
  held-out-error check and broader claim qualification (`SM-FIT-001`).
- **Limit:** The paper's fitted coefficients, error figures and hardware context
  are not defaults or validation data for another installation. CryoOpt has not
  independently reproduced its measurements or its full claim-status method.

### `P3-S02` · device temperature, equilibrium limits and circulation

- **Citation:** *Set-Membership Thermalization
  Bounds and Conditional Design Envelopes for Superconducting-Qubit Cryogenics*,
  dated 6 August 2026.
- **Use:** Explicit stage-to-device maps, equilibrium population/occupation and
  inverse limits (`SM-QUB-001`); low-temperature circulation and reduced-model
  relations (`SM-CIR-001`); conditional hard-limit intersections (`SM-ENV-001`).
- **Limit:** The paper's interval-calibrated map and coherence sensitivities are
  deferred. Its example coefficients and reference flow are not universal pump
  limits. Its reported holdout results do not validate a new system.

## Other authorities and project policy

- `SYS-SRC-001` in the [system source register](SYSTEM_SOURCE_REGISTER.md)
  defines SI units. It does not validate entered temperatures, flow, electricity
  or prices.
- `SRC-CONST-001` in the [source register](SOURCE_REGISTER.md) identifies
  NIST's CODATA constants. The new
  [study constants](PHYSICAL_CONSTANTS_0.2.0-draft.1.md) specifies their
  direct quantum use and retains the old constants version for old runs.
- The cost arithmetic in `SM-CST-001` uses researcher-supplied monetary
  inputs and unit conversion, not an empirical relation from either paper.

Each measurement dataset, circulation applicability domain, device-temperature
assumption and cost entry needs its own user-supplied provenance and conditions.
No generic paper benchmark is silently substituted for a user's system. All five
cards remain `not_assessed`.
