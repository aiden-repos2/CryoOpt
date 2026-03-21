# GLD-006 Curve-Domain Boundary Fixture

**Golden fixture ID:** `GLD-006`
**Revision:** 1
**Data class:** deliberately synthetic engineering data

GLD-006 verifies that CryoOpt treats authored conductivity and capacity curve
domains as inclusive at both endpoints and rejects authored operating points one
explicit 0.1 K step outside those domains. No extrapolation, clamping, or
endpoint substitution is permitted.

## Files

- `project.json` contains two valid scenarios evaluated through the full project,
  normalization, component, stage, and system path.
- `invalid_conductivity_outside.json` places a 4 K path endpoint below a material
  table whose first knot is 4.1 K.
- `invalid_capacity_outside.json` places a 4 K stage below a capacity table whose
  first knot is 4.1 K.
- `DERIVATION.md` contains the independent numerical oracle and validation
  expectations.

## Valid endpoint cases

| Scenario | Conductivity interval | Capacity endpoint | Expected support heat | Expected capacity |
|---|---|---|---:|---:|
| `lower-endpoint` | inclusive 4–10 K knots | lower knot at 4 K | 0.0003 W | 0.001 W |
| `upper-endpoint` | inclusive 10–20 K knots | upper knot at 10 K of a 4–10 K table | 0.0005 W | 0.002 W |

Both scenarios use synthetic constant-valued log-log conductivity tables and a
two-knot PCHIP capacity table. They are intended to verify numerical and domain
policy only, not to represent a real material or refrigerator.

## Invalid boundary

The invalid files are deliberately not analyzable SystemProjects. The strict
validation boundary must return `PROJECT_SCHEMA_INVALID` and identify either the
material-domain path or the capacity-domain stage. Tests assert those stable
root diagnostics and never attempt to normalize or analyze rejected projects.

Automated agreement is experimental verification. It does not promote this
synthetic fixture to validated scientific evidence.
