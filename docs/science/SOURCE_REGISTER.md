# CryoOpt v0.1 Scientific Source Register

**Register ID:** `SRC-REG-V01`
**Version:** `0.1.0-draft.1`
**Retrieved:** 2026-08-02

This register records the authoritative material used to draft the first v0.1
model cards. A citation supports only the stated relation or limitation. The citations do not establish the accuracy of a particular refrigerator model.

This mechanism-model register complements `SYSTEM_SOURCE_REGISTER.md`, which
defines shared `SYS-SRC-*` records. All unit references below use its single
`SYS-SRC-001` BIPM record rather than creating a duplicate identity.

## Registered sources

### `SRC-CONST-001` · 2022 CODATA constants

- **Citation:** E. Tiesinga, P. J. Mohr, D. B. Newell, and B. N. Taylor,
  *The 2022 CODATA Recommended Values of the Fundamental Physical Constants*,
  NIST constants database, Web Version 9.0, 2024.
- **Official database:** <https://physics.nist.gov/constants>
- **Version record:**
  <https://physics.nist.gov/cuu/Reference/versioncon.shtml>
- **Official table:** <https://physics.nist.gov/cuu/pdf/all.pdf>
- **Authority and scope:** Current NIST-hosted CODATA adjustment available on
  the retrieval date; supplies exact `c`, `h`, `k`, and the exact derived
  Stefan-Boltzmann relation and displayed value.
- **Rights:** Citation only.
- **Used by:** `SM-RAD-001`, `SM-CBL-001`, and `CONST-SI-001`.

### `SRC-CND-001` · variable-conductivity heat conduction

- **Citation:** M. S. Van Dusen, “Note on the Theory of Heat Conduction,”
  *Bureau of Standards Journal of Research* 4 (1930), RP178, pp. 753–756.
- **Official copy:**
  <https://nvlpubs.nist.gov/nistpubs/jres/4/jresv4n6p753_A2b.pdf>
- **Authority and scope:** Primary Bureau of Standards analysis of steady heat
  conduction with conductivity depending on temperature; supports the
  conductivity-integral formulation.
- **Limit:** It does not select CryoOpt's tabular interpolation rule.
- **Rights:** Citation only.
- **Used by:** `SM-CND-001` and `SM-CBL-001`.

### `SRC-CND-002` · cryogenic material-property practice

- **Citation:** P. E. Bradley and R. Radebaugh, “Properties of Selected
  Materials at Cryogenic Temperatures,” NIST, 2013.
- **Official record:**
  <https://www.nist.gov/publications/properties-selected-materials-cryogenic-temperatures>
- **Official database:** <https://trc.nist.gov/cryogenics/>
- **Official domain warning:**
  <https://trc.nist.gov/cryogenics/calculators/propcomp.html>
- **Authority and scope:** NIST critical evaluation of temperature-dependent
  cryogenic properties and explicit warning against relying on values outside a
  material's stated temperature range.
- **Limit:** No database curve becomes a CryoOpt catalog record until its exact
  specimen identity, extraction, uncertainty, and rights are known.
- **Rights:** Citation only.
- **Used by:** `SM-CND-001` and `SM-CBL-001`.

### `SRC-RAD-001` · enclosure-radiation foundations

- **Citation:** J. R. Howell and R. Siegel, *Thermal Radiation Heat Transfer,
  Volume II: Radiation Exchange Between Surfaces and in Enclosures*, NASA
  SP-164-VOL-2, 1969.
- **Official record and copy:**
  <https://ntrs.nasa.gov/citations/19690020939>
- **Authority and scope:** NASA special publication covering radiative exchange
  between surfaces and enclosures; supports the diffuse-gray resistance model.
- **Rights:** NTRS marks the work public and “Work of the US Gov. Public Use
  Permitted.” CryoOpt presently stores citation metadata only.
- **Used by:** `SM-RAD-001`.

### `SRC-RAD-002` · assumptions, view factors, and reciprocity

- **Citation:** G. Salazar, J. C. Droba, B. Oliver, and A. J. Amar,
  “Development and Verification of Enclosure Radiation Capabilities in the
  CHarring Ablator Response (CHAR) Code,” 46th AIAA Thermophysics Conference,
  2016, DOI 10.2514/6.2016-3388.
- **Official record:** <https://ntrs.nasa.gov/citations/20160006076>
- **Authority and scope:** NASA-authored primary work states opaque diffuse-gray
  and nonparticipating-medium assumptions and gives view-factor bounds,
  enclosure closure, and `A_i F_ij = A_j F_ji` reciprocity.
- **Rights:** NTRS marks the work public-use permitted; citation metadata only is
  stored here.
- **Used by:** `SM-RAD-001`.

### `SRC-ELC-001` · DC resistance and dissipated power

- **Citation:** NASA Glenn Research Center, “Ohm's Law,” editor and NASA
  official N. Hall, updated 2021-05-13.
- **Official page:**
  <https://www.grc.nasa.gov/www/k-12/airplane/ohms.html>
- **Authority and scope:** Official NASA educational reference states
  `V = I R` and resistive dissipation `P = I V = I² R`.
- **Limit:** It does not validate a component's supplied resistance, voltage,
  current, duty factor, or cryogenic operating condition.
- **Rights:** Linked official page; no source asset bundled.
- **Used by:** `SM-ELC-001`.

### `SRC-LOG-001` · power ratios in decibels

- **Citation:** A. Thompson and B. N. Taylor, *NIST Guide for the Use of the
  International System of Units*, NIST SP 811, 2008 ed., section 8.7.
- **Official record:** <https://www.nist.gov/pml/special-publication-811>
- **Official section:**
  <https://www.nist.gov/pml/special-publication-811/nist-guide-si-chapter-8>
- **Authority and scope:** Defines a power-level difference in bels as
  `log10(P/P0)` and therefore in decibels as `10 log10(P/P0)`.
- **Limit:** NIST notes this edition predates the 2019 SI revision; the
  logarithmic relation used here is unaffected, so use it only for the stated relation.
- **Rights:** Linked official page; no source asset bundled.
- **Used by:** `SM-ELC-001` and `SM-CBL-001`.

### `SRC-CBL-001` · transmission-line delay

- **Citation:** R. A. McConnell, *Avionics System Design for High Energy
  Fields: A Guide for the Designer and Airworthiness Specialist*, FAA final
  report, June 1987, pp. 23–24 of the report (PDF pp. 35–36).
- **Official copy:**
  <https://ntrs.nasa.gov/citations/19880019535>
- **Authority and scope:** FAA-sponsored report defines propagation velocity and
  propagation delay as path length divided by propagation velocity.
- **Limit:** It is not cryogenic product data and supplies no default velocity
  factor for a CryoOpt cable.
- **Rights:** Citation only.
- **Used by:** `SM-CBL-001`.

### `SRC-CBL-002` · RF-cable condition specificity

- **Citation:** U.S. Department of Defense, *Cables, Radio Frequency, Flexible
  and Semirigid, General Specification For*, MIL-DTL-17, document ID MIL-DTL-17.
- **Official record:**
  <https://quicksearch.dla.mil/qaDocDetails.aspx?ident_number=940>
- **Authority and scope:** Official DLA record shows RF cables are controlled by
  exact specification/revision and used as transmission lines and delay lines.
- **Limit:** It supplies neither a universal cable construction nor CryoOpt-ready
  cryogenic attenuation or thermal-property data.
- **Rights:** Metadata-only; each selected specification sheet or manufacturer
  record needs a separate rights decision.
- **Used by:** `SM-CBL-001`.
