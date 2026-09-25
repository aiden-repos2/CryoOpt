# Measured cable data

CryoOpt has five construction templates (`single-wire`, `twisted-pair`,
`semi-rigid-coax`, `flexible-coax`, and `custom-composite`). A template names
the parts and properties to supply; it contains **no hidden dimensions or
material values**. Every cable in a calculation still needs a researcher-
supplied construction, anchor positions, count and applicable materials.

The optional [Raicu SC-086 conductor seed](../../src/cryoopt/resources/raicu_sc086_conductors.v1.json)
contains **two material records, not a complete cable**: measured thermal
conductivity of the silver-coated inner and C7150 outer conductors of one
SC-086/50-SCN-CN cable. The [Zenodo dataset](https://doi.org/10.5281/zenodo.15238914)
provides the original CSVs under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/);
the [paper](https://doi.org/10.1140/epjqt/s40507-025-00427-1) describes the
measurements. CryoOpt transcribed all positive measurement rows into bounded
log-log interpolation tables. The inner record spans **2.217600659–292.6994447
K** and the outer record **1.990086814–297.6816905 K**. CryoOpt rejects use
outside each record's knots. The sample-specific values do not establish the
properties of every CuNi cable. The dielectric needs its own data. Do not claim this seed predicts a room-temperature-to-millikelvin
line, mass, attenuation, or delay.

The current registry permits `pending` records when they are explicitly
selected for a calculation; it blocks `quarantined` and
`rejected` records.

## Supply a custom cable

The [GLD-002 synthetic project](../../examples/golden/gld_002/project.json)
demonstrates a complete **inline** cable construction: each constituent has
its own cross-section, material conductivity with units and domain, and optional
density; the cable assembly supplies count, ordered thermal anchors and
assumptions. The values are deliberately hand-calculable synthetic inputs, not
a real product specification. Run it as a working example:

```console
cryoopt analyze examples/golden/gld_002/project.json \
  --scenario ideal-intercepts --compact
```

For your own design, copy a project to your workspace and replace the synthetic
values with your measured or cited properties. Use the applicable template to
check which constituents you need; for a semi-rigid coax, supply center
conductor, dielectric and outer conductor independently. Record source and
measurement conditions in each inline material. Supply cross-sectional areas,
temperature knots or a justified constant value, anchor positions, and stage
capacities for your exact system. If a property is unknown, leave optional
mass/RF fields absent; do not substitute a guessed value. If any segment
crosses a material's temperature domain, the analysis must fail rather than
extrapolate.

Python callers can explicitly load the measured seed and pass its registry
when a project pins its exact catalog manifest and uses one of its material
record IDs:

```python
from cryoopt import analyze_project_file
from cryoopt.catalogs import load_raicu_sc086_materials

registry = load_raicu_sc086_materials()
run_or_validation = analyze_project_file(
    "your_project.json", catalog_registry=registry
)
```

The seed is opt-in: loading it does not add a cable, change a project, or fill
missing properties. To use it with a file-backed project, add to `catalog_manifests` the complete `manifest` from the [bundled catalog](../../src/cryoopt/resources/raicu_sc086_conductors.v1.json).

Then replace the `material` of the appropriate cable constituent with a
catalog reference. The two available `record_id` values are
`sc086-silver-coated-inner-conductor` and `sc086-c7150-outer-conductor`; both
use version `1.0.0`. For example:

```json
{
  "source_kind": "catalog",
  "catalog_id": "raicu-2025-sc086-conductor-materials",
  "record_id": "sc086-silver-coated-inner-conductor",
  "record_version": "1.0.0"
}
```

Keep the cable's geometry, cross-sections, anchors, and any dielectric or other
materials as separately sourced inputs. If both seed materials are used, every
thermal segment must stay within their shared measured range,
**2.217600659–292.6994447 K**. Otherwise CryoOpt rejects the calculation; it
does not extrapolate. The sample-specific values must not be assigned to an
unverified cable construction.

The exact manifest pin is the opt-in selector; there is no global default or
implicit fallback. With that pin and at least one matching material reference,
ordinary `cryoopt validate`, `cryoopt analyze`, and `cryoopt compare` commands
and the desktop **Validate**, **Analyze**, and **Compare** actions resolve the
installed seed automatically. No unpinned project uses it, and a wrong version
or hash fails. In-memory Python inputs without a source path still require the
explicit registry shown above. For `cryoopt optimize`, supply the exact catalog
JSON using `--catalog` so the saved study can archive its input snapshot. A
researcher may instead use inline or project-relative custom records throughout,
as GLD-002 and GLD-009 do.
