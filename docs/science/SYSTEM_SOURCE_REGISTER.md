# CryoOpt System-Model Source Register

**Register version:** `0.1.0-draft.1`
**Prepared:** 2026-08-02

## Scope

This register supports `SM-NET-001`, `SM-CAP-001`, and `SM-BAL-001`. It records
method and unit references only. It contains no refrigerator performance curve,
material property, or benchmark standing in for the user's system. Every actual
capacity curve and heat contribution requires its own system-specific provenance,
conditions, and applicability limits.

Only citations and lawful links are stored. No external source file or
copyrighted table is bundled by this register.

## External sources

### SYS-SRC-001 · International System of Units

- **Authority:** Bureau International des Poids et Mesures (BIPM).
- **Citation:** *The International System of Units (SI)*, 9th edition (2019),
  updated 2026. DOI: [10.59161/AUEZ1291](https://doi.org/10.59161/AUEZ1291).
- **Official landing page:** [BIPM SI Brochure](https://www.bipm.org/en/publications/si-brochure).
- **Retrieved:** 2026-08-02.
- **Use:** Kelvin, watt, and dimensionless-quantity conventions in the model
  cards. It does not support CryoOpt accounting or applicability policy.
- **Quality:** Authoritative metrology source. Catalog-data class P1–PX is not
  applied to this standards reference.
- **Rights:** BIPM identifies the brochure as CC BY 4.0. This repository stores
  citation metadata and links only; any future excerpt must retain attribution.

### SYS-SRC-002 · First-law energy conservation

- **Authority:** NASA Glenn Research Center.
- **Citation:** “First Law — Internal Energy,” *Beginner's Guide to
  Aeronautics*. [Official page](https://www1.grc.nasa.gov/beginners-guide-to-aeronautics/first-law-internal-energy/).
- **Retrieved:** 2026-08-02; the page exposes no stable revision identifier.
- **Use:** Supports the first law as conservation of energy and the need for an
  explicit sign convention. The CryoOpt steady-state nodal ledger is an internal
  discretization/accounting policy derived under its stated assumptions.
- **Quality:** Official explanatory source; not a CryoOpt or cryostat validation
  dataset.
- **Rights:** Citation/link only; redistribution rights for the page were not
  assessed because no source content is bundled.

### SYS-SRC-003 · PCHIP numerical method

- **Authors:** F. N. Fritsch and J. Butland.
- **Citation:** “A Method for Constructing Local Monotone Piecewise Cubic
  Interpolants,” *SIAM Journal on Scientific and Statistical Computing* 5(2),
  300–304 (1984). DOI: [10.1137/0905021](https://api.crossref.org/works/10.1137/0905021).
- **Use:** Primary source for the local monotonicity-preserving piecewise cubic
  Hermite interpolation method selected for tabulated capacity curves.
- **Quality:** Primary numerical-method paper. Catalog-data class P1–PX is not
  applied to method literature.
- **Rights:** Metadata and DOI only. The copyrighted article is not bundled;
  redistribution was not assessed.

### SYS-SRC-004 · SciPy PCHIP implementation contract

- **Authority:** SciPy project.
- **Citation:** `scipy.interpolate.PchipInterpolator`, current online API
  documentation at retrieval. [Official documentation](https://docs.scipy.org/doc/scipy/reference/generated/scipy.interpolate.PchipInterpolator.html).
- **Retrieved:** 2026-08-02.
- **Use:** Confirms increasing nonduplicate abscissae, knot interpolation,
  shape-preserving behavior, and the configurable extrapolation behavior of the
  library implementation.
- **Required CryoOpt override:** SciPy documents extrapolation as configurable
  and its current default as enabled. CryoOpt must precheck the inclusive source
  domain and explicitly disable extrapolation; the library default is not the
  CryoOpt policy.
- **Quality:** Official implementation documentation, subordinate to the primary
  algorithm paper for scientific method identity.
- **Rights:** Citation/link only. No documentation or source copy is bundled.
- **Implementation range:** `pyproject.toml` declares `scipy>=1.15,<2`; release
  and run evidence records the exact installed version. Automated tests verify
  knot reproduction, inclusive-domain handling, interior shape bounds, and
  explicit `extrapolate=False` behavior across the supported matrix.

### CRYOOPT-SYS-001 · Stage accounting

The [model cards](../../model_cards/) describe how CryoOpt sums signed heat flows, computes reserve and handles incomplete or inapplicable capacity data. These choices define a calculation, not measured performance.
