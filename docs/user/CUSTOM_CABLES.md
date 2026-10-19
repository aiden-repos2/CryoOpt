# Custom cable records

CryoOpt separates cable shape from cable data. Built-in construction templates
describe which longitudinal constituents to enter, but they contain no dimensions,
material properties, attenuation, or manufacturer defaults.

Available template IDs are:

- `single-wire`
- `twisted-pair`
- `semi-rigid-coax`
- `flexible-coax`
- `custom-composite`

Use `cryoopt.catalogs.get_cable_template()` to inspect a template. A template is
guidance for constructing an `InlineCableRecord`; it is not itself calculable.

## Describe the exact cable

For a real product, identify the exact manufacturer, part number, and revision in
`subject` and `origin_note`. Generic names such as UT-085, UT-047, NbTi, CuNi, or
stainless steel do not uniquely define a construction or property curve.

Enter every longitudinal constituent that materially conducts heat. Each requires:

- a unique `constituent_id`;
- its multiplicity and cross-sectional area;
- an inline or catalog material record with thermal conductivity over the full
  anchor-temperature range;
- density when mass is required.

List excluded plating, braids, jackets, connectors, and thermalization hardware in
the cable assembly's `omissions`. For a braided shield, supply a sourced effective
longitudinal area and state the approximation.

## Units and applicability

Every dimensional input is a `{"value": ..., "unit": "..."}` object. Common units
include `mm^2` for area, `W/(m*K)` for conductivity, `kg/m^3` for density, `m/s`
for phase velocity, and `dB/m` for attenuation. CryoOpt converts compatible units
to SI and does not infer missing units.

An attenuation rate is valid only at its documented frequency, temperature,
geometry, and test conditions. Supply those facts in `attenuation_conditions` and
use matching `electrical_metric` values on the cable assembly. Do not reuse a
room-temperature rate as a cryogenic value unless the source explicitly supports
that use. CryoOpt does not extrapolate thermal-property curves beyond their stated
temperature domain.

## Minimal inline record

The following is valid input for `CableAssembly.construction`. Its values are
synthetic schema examples, not properties of any real cable; replace every value
and condition with data applicable to the cable being modeled.

```json
{
  "source_kind": "inline",
  "record_id": "my-lab-cable",
  "record_version": "1.0.0",
  "origin_note": "Synthetic example; replace with the exact product or lab source.",
  "source_conditions": [
    "Synthetic example only; no physical performance claim."
  ],
  "subject": "Custom researcher-supplied cable",
  "constituents": [
    {
      "constituent_id": "conductor",
      "multiplicity": 1,
      "cross_section": {"value": 0.01, "unit": "mm^2"},
      "material": {
        "source_kind": "inline",
        "record_id": "my-lab-material",
        "record_version": "1.0.0",
        "origin_note": "Synthetic example; replace with sourced material data.",
        "source_conditions": [
          "Synthetic example only; no physical performance claim."
        ],
        "subject": "Custom material",
        "conductivity_model": {
          "model_kind": "constant",
          "conductivity": {"value": 0.1, "unit": "W/(m*K)"},
          "temperature_domain": {
            "minimum": {"value": 4.0, "unit": "K"},
            "maximum": {"value": 300.0, "unit": "K"}
          }
        }
      },
      "density": {"value": 8000.0, "unit": "kg/m^3"}
    }
  ],
  "phase_velocity": {"value": 200000000.0, "unit": "m/s"},
  "attenuation_rate": {"value": 0.3, "unit": "dB/m"},
  "attenuation_reference_frequency": {"value": 5.0, "unit": "GHz"},
  "attenuation_reference_temperature": {"value": 4.0, "unit": "K"},
  "attenuation_conditions": [
    "Synthetic reference at 5 GHz and 4 K; replace with sourced conditions."
  ]
}
```

Inline researcher data remains usable but unreviewed. CryoOpt reports that status
and does not present it as validated reference data.

Add optional `provenance` to the construction and to each material record when
you have structured citations, license information, uncertainty descriptions, or
record references. Each constituent can cite its own property source. See the
[record metadata example](RECORD_METADATA.md) for the exact object to add.
Metadata is preserved through project and catalog exchange, including nested
custom materials; it does not change nominal cable calculations or propagate
uncertainty into results.

The [cable data guide](CABLE_DATA.md) identifies the optional Raicu
measured-conductor seed, its narrow temperature ranges, and a working synthetic
custom-cable project. The seed is two material records, not a complete cable.

## Measured heat leak per cable or wire

When measured or estimated stage-specific heat leak is available instead of a
construction model, add a `counted_empirical` item to `system.heat_sources`:

```json
{
  "kind": "counted_empirical",
  "source_id": "measured-wires-4k",
  "receiving_stage_id": "stage-4k",
  "power_per_line": {"value": 2.5, "unit": "uW"},
  "count": 24,
  "category": "wiring",
  "origin_kind": "measured",
  "source_note": "Synthetic format example; replace with your measurement source.",
  "validity_conditions": [
    "Replace with the tested cable, anchors, temperatures, and operating conditions."
  ]
}
```

This example yields 60 uW at the receiving stage. Count and per-line power are
required; CryoOpt preserves them separately and multiplies once. Use a separate
source for each measured stage load. All counted lines must share the supplied
conditions; CryoOpt does not infer their temperature dependence.

Replace the corresponding modeled cable heat with this source to avoid counting
the same load twice. It does not provide cable geometry, mass, attenuation, or
channel capacity. Its count does not automatically track a cable assembly or a
generated cable optimization choice. To compare measured-only counts, provide
a complete scenario for each count and choose **Compare scenarios**. The
optimizer holds the heat sources fixed while it changes the wiring.

## Reuse cable and material catalogs

A cable catalog record can reference a material in a separate catalog. Declare
both catalog manifests in the project, including the material catalog even when
it is reached only through the cable. File-based analysis loads the catalogs
needed by the selected scenario and follows those material references. A missing
catalog used only by another scenario does not prevent analysis of the selected
one. Full-project validation still checks every declared catalog.

Saved runs include the original consumed catalog records as well as their resolved
values. This keeps an inline material distinct from a catalog reference even when
their properties and record names happen to match. Catalog CSV exchange supports
the same tabulated curves as JSON, within the documented 50 MiB bundle limit.
