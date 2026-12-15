# Import wiring and materials

A cable can carry heat from a warm stage to each colder stage along its route.
CryoOpt needs the distance between anchors, the area of each material that runs
along the cable and how well that material conducts heat over the full
temperature range. A part number alone cannot supply those values.

## Try the four sample tables

1. Choose **Measurements → Save sample CSVs…** and pick a parent folder.
   The app creates a **CryoOpt CSV samples** folder there.
2. Choose **File → Open synthetic wiring example** and select `baseline`.
3. Choose **Measurements → Import wiring and materials…**. Select each file
   in the matching row below and choose **Review**.

   | File | What it describes |
   | --- | --- |
   | [wiring_cables.csv](../../src/cryoopt/resources/wiring_cables.csv) | Two additional twisted pairs of the same construction |
   | [wiring_anchors.csv](../../src/cryoopt/resources/wiring_anchors.csv) | Six anchors from the room-temperature boundary to the mixing chamber |
   | [wiring_geometry.csv](../../src/cryoopt/resources/wiring_geometry.csv) | Two conductors per pair, each with an area of 0.01 mm² |
   | [wiring_conductivity.csv](../../src/cryoopt/resources/wiring_conductivity.csv) | Synthetic conductivity values from 0.01 K to 300 K |

4. Check the target scenario, count, route and material ranges. Choose **Apply**
   to add all the tables together. **Edit → Undo** reverses the entire import.
5. Choose **Analysis → Analyze selected scenario**. The added cable has five
   segments. Its four conductors have a combined mass of 0.5508 g based on
   the sample length, area and density. The sample omits insulation.

The example treats the new pairs as additional wiring. If your measured loads
already cover these cables, remove the duplicate heat sources before analyzing.
If cooling was measured above a baseline, **Review measurement import** asks
which loads were present during that measurement. Only loads added above
the baseline consume the remaining cooling power. Check each stage separately.

## Enter your own cables

Save tables as UTF-8 CSV. Keep the column names and units shown here. IDs can
contain lowercase letters, digits, hyphens, underscores and periods. Begin and
end each ID with a letter or digit. The file names may change.

**Cables.** Use one row per assembly. Give it a new `cable_id`, a positive
whole-number `count` of identical cables and the `construction_id`. You can
reuse a construction from another scenario in the same project by entering
its `record_id`. When versions differ, include `record_version`. The importer
adds cables and leaves existing assemblies intact.

**Anchors.** Use one row for each `cable_id` and `stage_id` pair. Enter
`distance_m` as the cumulative distance along the cable in meters. If one
segment is 0.4 m and the next is 0.3 m, the first three positions can be
0, 0.4 and 0.7. Enter at least two distinct anchors per cable, starting at
the warm end. Positions must increase and temperatures must decrease.
All anchors need stage IDs and temperatures in the selected scenario.
You can import cables before filling in the rest of the project.

**Geometry.** Skip this table when all constructions already exist. For each
new `construction_id`, choose a `template_id` and enter one row per
`constituent_id`. The templates specify which parts to enter.

| `template_id` | Required `constituent_id` values | Optional values |
| --- | --- | --- |
| `single-wire` | `conductor` | `insulation`, `plating` |
| `twisted-pair` | `conductor-a`, `conductor-b` | `insulation-a`, `insulation-b`, `shield`, `jacket` |
| `semi-rigid-coax` | `center`, `dielectric`, `outer` | `plating`, `jacket` |
| `flexible-coax` | `center`, `dielectric`, `shield` | `plating`, `jacket` |
| `custom-composite` | At least one part with a unique ID you choose | Additional named parts |

Enter a positive integer `multiplicity` for identical parts **within one
cable**, the area of **one** part in `area_mm2` and its `material_id`.
Use a sourced effective area for a braided shield. Supply `density_kg_m3`
for each part if you need the cable mass. In the sample, two rows describe
the two conductors in each pair, so both rows have a multiplicity of one.

**Conductivity.** Skip this table for materials already in the project.
Enter each new `material_id` at two or more increasing `temperature_K`
values with positive `conductivity_W_per_m_K` readings in W/(m·K). CryoOpt
interpolates on logarithmic axes. The data for every material must span the
coldest through warmest anchors of each cable that uses it. If the curve
stops at 4 K, obtain lower-temperature data before using it at 20 mK.

**Sources and versions.** Include `source` and `conditions` on every geometry
and conductivity row. Use consistent values for the same record. You can also
supply `subject` for the product or material name, `record_version` for its
revision and `grade` in the conductivity table. The default subject is the
record ID and the default version is `1.0.0`. Use distinct IDs or versions
for different property sets.

To use an exact record from a catalog declared in the project, supply
`catalog_id` and `record_version` in the cables table or `material_catalog_id`
and `material_version` in the geometry table. Save the project before using
relative catalog files. The import checks the referenced records and keeps
their links. See [Custom cable records](CUSTOM_CABLES.md) for optional
electrical properties, assumptions and measured per-line heat loads.
