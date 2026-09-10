# SM-FIT-001 — System-scoped temperature-response fits

| Field | Value |
|---|---|
| Implemented model version | `1.0.0` |
| Card version | `0.2.0-draft.2` |
| Evidence | `not_assessed` |
| Source | `P3-S01` in the [Phase 3 source register](../docs/science/PHASE3_SOURCE_REGISTER_0.2.0-draft.2.md) |

## Calculation and inputs

A supplied dataset identifies its installation, configuration, operating state,
stage, load-zero/reference basis, units, load domain, point IDs, and calibration
or holdout role. Only calibration points determine coefficients. Holdouts retain
their original roles and are scored without refitting.

Plate candidates are isolated affine responses in either `Q_50` or `Q_4`, an
additive two-load response, and
`T = a + b Q_50 + c Q_4 + d Q_50 Q_4`. Mixing-chamber candidates are
`T = a + b P` and `T = sqrt(a + b P)`. Both MXC candidates minimize squared
**temperature** residuals. The square-root fit uses a bounded nonlinear solve,
not least squares in temperature squared. Coefficients retain family-specific
units. Outputs include predictions, observed-minus-predicted residuals,
calibration RMSE, and held-out MAE/RMSE/maximum error when holdouts exist.

When the user declares a held-out metric/tolerance and intended use before
evaluation, `predeclared_holdout_threshold_status` is `met` if any requested
candidate has a usable held-out score at or below the threshold, `not_met` if
every requested candidate has a usable held-out score above it, or
`indeterminate` when the requested comparison is unavailable or post hoc. No
criterion means no threshold status.

## Boundary and evidence

Rank-deficient calibration, invalid radicands, out-of-domain points and failed
solves cannot produce usable coefficients. The fitted intercept includes the
dataset's background at its declared load zero. An applied heater-load fit is
not automatically a total-heat map or a per-pulse-tube capacity curve. Results
are tied to the supplied source configuration and domain; small residuals do
not establish transfer to another refrigerator. The threshold status is narrower
than the paper's broader hardware-qualification method.

Synthetic-coefficient, split-isolation, domain, baseline and failure tests
check software behavior. The paper's underlying measurement fit has not been
independently reproduced.
