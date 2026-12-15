# Measured cable data

CryoOpt has five construction templates (`single-wire`, `twisted-pair`,
`semi-rigid-coax`, `flexible-coax` and `custom-composite`). A template lists
the parts and properties you need. Supply the dimensions, materials, anchor
positions and count for each cable.

The [Raicu SC-086 catalog](../../src/cryoopt/resources/raicu_sc086_conductors.v1.json)
contains thermal conductivity measurements for two conductors from one
SC-086/50-SCN-CN cable. The [Zenodo dataset](https://doi.org/10.5281/zenodo.15238914)
provides the original CSVs under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
The [paper](https://doi.org/10.1140/epjqt/s40507-025-00427-1) describes the
measurements. CryoOpt uses all positive measurements and interpolates in
log-log space within each conductor's measured range.

| Conductor | Temperature range |
| --- | --- |
| Silver-coated inner conductor | 2.217600659–292.6994447 K |
| C7150 outer conductor | 1.990086814–297.6816905 K |

Neither record covers a full line from room temperature to millikelvin
temperatures. Check that the sample matches your cable. Supply separate
data for the dielectric, mass, attenuation and delay as needed.

You can select `pending` records explicitly. CryoOpt blocks `quarantined`
and `rejected` records.

## Supply a custom cable

The [GLD-002 synthetic project](../../examples/golden/gld_002/project.json)
defines each part of the cable in the project file. Each part has a cross-section,
conductivity with units and a temperature range, and an optional density.
The cable assembly specifies the count, ordered thermal anchors and assumptions.
You can check the example by hand with the synthetic values provided.

```console
cryoopt analyze examples/golden/gld_002/project.json \
  --scenario ideal-intercepts --compact
```

For your own design, copy a project to your workspace and replace the synthetic
values with your measured or cited properties. Use the applicable template to
check which constituents you need. For a semi-rigid coax, supply center
conductor, dielectric and outer conductor independently. Record source and
measurement conditions in each inline material. Supply cross-sectional areas,
temperature knots or a justified constant value, anchor positions, and stage
capacities for your exact system. If a property is unknown, leave optional
mass and RF fields blank. CryoOpt rejects a segment if its temperatures
extend beyond the range covered by any of its material records.

## Use the bundled measurements

In Python, pass the catalog to a project that specifies the matching manifest
and references at least one of the two material records.

```python
from cryoopt import analyze_project_file
from cryoopt.catalogs import load_raicu_sc086_materials

registry = load_raicu_sc086_materials()
run_or_validation = analyze_project_file(
    "your_project.json", catalog_registry=registry
)
```

Loading the catalog leaves your project unchanged. To use it in a saved project,
copy the complete `manifest` from the [bundled catalog](../../src/cryoopt/resources/raicu_sc086_conductors.v1.json)
into the project's `catalog_manifests` list.

Then replace the `material` of the appropriate cable constituent with a
catalog reference. The two available `record_id` values are
`sc086-silver-coated-inner-conductor` and `sc086-c7150-outer-conductor`.
Both use version `1.0.0`. This reference selects the inner conductor.

```json
{
  "source_kind": "catalog",
  "catalog_id": "raicu-2025-sc086-conductor-materials",
  "record_id": "sc086-silver-coated-inner-conductor",
  "record_version": "1.0.0"
}
```

Keep the cable's geometry, cross-sections, anchors, and any dielectric or other
materials as separately sourced inputs. If you use both records, every
thermal segment must stay within their shared measured range,
**2.217600659–292.6994447 K**.

With the exact manifest and a matching material reference, the desktop and
`cryoopt validate`, `cryoopt analyze` and `cryoopt compare` load the catalog
automatically. CryoOpt rejects a mismatched version or checksum. In-memory
Python inputs without a source path still require the registry shown above.
For `cryoopt optimize`, pass the matching catalog JSON with `--catalog` so
the saved study includes its inputs. You can also define materials directly
or use project-relative records, as GLD-002 and GLD-009 do.
