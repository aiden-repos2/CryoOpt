# SM-CAP-001 — Cooling-capacity evaluation

| Field | Value |
|---|---|
| Model ID | `SM-CAP-001` |
| Card version | `0.1.0-draft.1` |
| Planned implementation model version | `1.0.0` |
| Numerical policy | `NUM-001` |
| Evidence state | `not_assessed` |

## Claim and boundary

This model evaluates a user- or catalog-supplied one-dimensional cooling-capacity
record at a prescribed stage temperature. It returns the capacity supported by
that exact record and its declared configuration. It does not predict a
refrigerator's curve, normalize unlike machines, or replace missing system data
with a literature benchmark.

PCHIP is a sourced numerical interpolation method. The capacity basis,
configuration matching, no-extrapolation rule, and status behavior are CryoOpt
policy. A valid interpolation does not prove that the underlying capacity data
apply to the user's refrigerator.

## Inputs and outputs

A capacity record selects exactly one representation:

- constant nonnegative capacity in watts; or
- at least two knots `(T_k, C_k)` with strictly increasing finite `T_k > 0 K`
  and finite `C_k >= 0 W`.

It also owns:

- `capacity_basis`: `total_heat_lift` or `incremental_external_load`;
- a baseline/configuration identifier;
- the complete held-constant and other-stage conditions needed to assess the
  one-dimensional slice;
- source identity, domain, uncertainty, and applicability status.

The output contains capacity in watts, basis and baseline identities,
applicability, evidence references, and diagnostics.

## Governing relations and algorithm

For a constant record:

`C(T) = C_0` inside its declared temperature and configuration domain.

For a tabulated record:

`C(T) = PCHIP({T_k, C_k}, T)`.

The Fritsch–Butland method (`SYS-SRC-003`) constructs a local monotonicity-
preserving piecewise cubic Hermite interpolant. CryoOpt uses the official SciPy
implementation described by `SYS-SRC-004`, with explicit out-of-domain rejection
and extrapolation disabled. Knot values must be reproduced. Because the method is
shape preserving, interval results must remain within the adjacent knot extrema;
CryoOpt nevertheless treats any negative or nonfinite result as an internal
scientific failure rather than clamping it.

No log transform, smoothing, regression, cross-stage coupling, or implicit
resampling is part of this model.

## Applicability and accounting policy

The temperature domain is the inclusive knot interval intersected with any
narrower declared source domain. Evaluation outside it is an error. All recorded
configuration conditions must match or be explicitly assessed:

- a full match permits an `applicable` capacity result;
- a mismatched held-constant or other-stage condition may retain a numerical
  screening value, labeled `screening_only`;
- missing conditions needed to judge the slice make the capacity comparison
  unavailable rather than silently applicable.

The source record, not the project, is authoritative for capacity basis and
baseline. `SM-BAL-001` performs the basis-specific comparison. This card does not
classify heat contributions.

## Assumptions and exclusions

- Stage temperature is prescribed, not solved (`A-002`).
- One-dimensional stage slices are evaluated independently (`A-007`).
- The source's machine, compressor, settings, circulation, simultaneous loads,
  and other stated conditions define applicability.
- No interpolation between machine configurations or coupled capacity surfaces.
- No extrapolation, endpoint clamping, negative-capacity repair, or generic
  fallback curve.

## Units and uncertainty

Temperature is kelvin and capacity is watt in the normalized model, following
`SYS-SRC-001`. v0.1 propagates no capacity uncertainty. Published or supplied
uncertainty metadata remains attached; missing uncertainty remains unknown.

## Diagnostics and failure behavior

Errors cover duplicate or unordered temperatures, nonfinite data, `T <= 0 K`,
negative capacity, out-of-domain evaluation, missing basis/baseline identity, and
missing conditions required for applicability. A configuration mismatch produces
`screening_only`, not a false feasible/infeasible system claim. No invalid curve
returns a numeric substitute.

## Source boundary

- `SYS-SRC-001` establishes SI quantities and units.
- `SYS-SRC-003` is the primary numerical-method source.
- `SYS-SRC-004` is the official implementation reference; its version must be
  pinned and rechecked when the dependency set is adopted.
- `CRYOOPT-SYS-001` owns capacity basis, applicability, no-extrapolation, and
  diagnostic policy.

Every actual cooling curve requires a separate system-specific data record. A
generic published curve can validate interpolation handling only; it cannot
validate capacity for another refrigerator or operating configuration.
