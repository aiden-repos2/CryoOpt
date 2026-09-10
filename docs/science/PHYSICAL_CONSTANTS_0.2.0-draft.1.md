# Physical constants for optional studies

**Record ID:** `CONST-SI-001`

**Record version:** `0.2.0-draft.1`

This record extends the [unchanged v0.1 record](PHYSICAL_CONSTANTS_0.1.0-draft.1.md)
for version 2 projects with optional studies. The defining SI values are
unchanged. The difference is that `h` and `k_B` are now used directly by
`SM-QUB-001`; old version 1 runs retain their original policy and hashes.
`SRC-CONST-001` and `SYS-SRC-001` identify the [NIST CODATA table](https://physics.nist.gov/cuu/pdf/all.pdf)
and [SI Brochure](https://doi.org/10.59161/AUEZ1291), respectively.

| Constant | Value used by code | SI unit | Use in studies |
|---|---:|---|---|
| Planck constant `h` | `6.62607015e-34` | `J s` | Energy gap `h f` at linear frequency `f` in Hz |
| Boltzmann constant `k_B` | `1.380649e-23` | `J K^-1` | Thermal exponent `h f/(k_B T)` |
| Speed of light `c` | `299792458` | `m s^-1` | Existing cable-delay model; no new Use in studies |
| Stefan–Boltzmann constant `sigma` | `5.6703744191844294e-8` | `W m^-2 K^-4` | Existing radiation model; no new Use in studies |

The first three are exact SI defining values; `sigma` is derived from them and
stored as the versioned binary64 value already used by CryoOpt. A run records
the constants-version string. `SM-QUB-001` evaluates the ratio using the code's
binary64 constants, so rounding and finite-range behavior belong to its
numerical contract, not to a claim of exact machine arithmetic.

This record supplies constants, not a measured qubit effective temperature or
evidence that an equilibrium model fits a particular device.
