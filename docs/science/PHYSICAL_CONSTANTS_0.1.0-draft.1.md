# CryoOpt Physical Constants Record

**Record ID:** `CONST-SI-001`
**Record version:** `0.1.0-draft.1`
**Target model set:** CryoOpt v0.1
**Status:** Draft; usable for experimental implementation, not validated claims
**Source:** `SRC-CONST-001`, 2022 CODATA, NIST Web Version 9.0
**Unit authority:** `SYS-SRC-001`, SI Brochure 9th ed., version 4.01

## Values and use

| Name | Symbol | Exact defining value or relation | SI unit | v0.1 use |
|---|---:|---:|---:|---|
| Speed of light in vacuum | `c` | `299792458` exactly | `m s^-1` | Cable phase velocity when a supplied velocity factor is supplied |
| Planck constant | `h` | `6.62607015e-34` exactly | `J s` | Provenance input to the Stefan-Boltzmann relation; no direct v0.1 kernel use |
| Boltzmann constant | `k_B` | `1.380649e-23` exactly | `J K^-1` | Provenance input to the Stefan-Boltzmann relation; no direct v0.1 kernel use |
| Stefan-Boltzmann constant | `sigma` | `2 pi^5 k_B^4 / (15 h^3 c^2)` exactly | `W m^-2 K^-4` | `SM-RAD-001` |

The NIST table displays `sigma = 5.670374419...e-8 W m^-2 K^-4` and marks it
exact because it is derived from exact SI defining constants. “Exact” describes
the mathematical quantity, not an infinite-precision decimal stored in software.

## Proposed binary64 representation

The v0.1 numerical kernel is planned to use IEEE-754 binary64. The proposed
correctly rounded binary64 value of `sigma`, independently regenerated from the
exact relation with 80-decimal-digit arithmetic, is:

```text
decimal: 5.6703744191844294e-8
hex:     0x1.e714da26d017ap-25
```

The implementation must consume the versioned committed value, not recompute it
through platform-dependent intermediate rounding. A constants test must compare
the binary64 bit pattern and dimensional unit. The integer `c` is exactly
representable in binary64, but kernels should retain its exact integer identity
until numeric evaluation.

## Numerical and change policy

- A constant is referenced by record ID and version in each `AnalysisRun`.
- No model file may contain another copy of these values.
- Display precision never changes the stored value.
- A source revision or a changed binary representation creates a new record
  version and requires affected validation evidence to be rerun.
- `h` and `k_B` are included only to make the exact derivation of `sigma`
  auditable.
- No measured constant with nonzero uncertainty is introduced by this record.
