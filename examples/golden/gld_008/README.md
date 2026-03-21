# GLD-008 · Explicit duplicate-owner guard

This fixture demonstrates CryoOpt's strongest current double-counting guard:
component owner IDs are globally unique within one scenario. Thermal-path IDs,
cable IDs, and heat-source IDs share that ownership namespace and also cannot
collide with node IDs.

`project.json` is the valid control. It contains one explicitly owned 3 W fixed
load on a stage with 10 W capacity. `project.duplicate-owner.invalid.json` adds a
second copy of that physical contribution with the same `payload-load` owner ID.
The duplicate would also generate the same `payload-load-fixed` contribution
identity, so validation rejects the project before normalization or analysis.

The guard is intentionally structural. It can identify repeated explicit owner
IDs and direct namespace collisions. It cannot infer that two differently named
sources describe the same physical heater, cable, support, or parasitic load.
CryoOpt does not compare prose, equal numerical values, or similar metadata to
guess physical identity; researchers remain responsible for assigning truthful,
stable ownership IDs.

Run the focused case with:

```shell
pytest -q tests/golden/test_gld_008_double_counting.py
```

All values are synthetic and make no physical performance claim.
