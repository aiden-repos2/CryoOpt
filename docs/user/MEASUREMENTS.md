# Build or refine a refrigerator model with CSVs

Choose **Measurements → Save sample CSVs…**. Select a folder where CryoOpt
can create a new **CryoOpt CSV samples** directory. The nine CSVs contain
synthetic data. The app reads UTF-8 files with a header row and a comma
between fields. Keep the headers when you replace the example values.

An import shows the target scenario and proposed edits. Check them and
choose **Apply** or **Open draft**. Cancel leaves the system untouched.
A bad row stops the import. Fix the indicated line and column and try again.
**Edit → Undo** reverses one import, including all related tables and
baseline decisions. An unfinished system can accept measurements. Choose
**File → Save local draft…** to keep it between sessions.

## Start with just a heater sweep

1. Choose **File → Start from measurements…** and open
   [heater_mxc.csv](../../src/cryoopt/resources/heater_mxc.csv).
   The fit uses four calibration readings. The two held-out readings
   measure how well it predicts temperatures it did not fit.
2. Check the source, zero reference, load range and errors. Choose **Open
   draft**. CryoOpt creates a version 2 project with a scenario named
   `measured`, the target stage, response dataset and fit study. The starting
   temperature comes from the lowest combined calibration load. Set the
   intended operating temperature before calculating a heat budget.
3. Save a local draft. To reopen it, choose **File → Open…**, select the
   `.cryodraft` file and choose **Recover copy**. **Measurements → Review
   fit or estimate temperature…** works even with just the measured stage.
4. To try a thermal budget, choose **Measurements → Add stages from CSV…**
   with [add_stages.csv](../../src/cryoopt/resources/add_stages.csv). This adds
   the room-temperature boundary and four other refrigerated stages.
   Add [wiring and materials](WIRING_CSV.md) and the heat-load sample below.
   Check that you have entered all relevant supports, radiation and loads.
5. **Analysis → Validate** checks the whole project. Every scenario needs
   a boundary and a refrigerated stage. If you made a copy before adding the
   boundary, add it to both scenarios. Once valid, choose **Analyze selected
   scenario**. A missing capacity leaves the corresponding margin unavailable.
   For margins, supply a separately sourced [cooling curve](DESKTOP_WORKFLOWS.md#import-a-cooling-power-curve)
   for each refrigerated stage. When adding the first capacity manually,
   include `SM-CAP-001` version `1.0.0` in the project's model versions.

## Calibrate an existing scenario

Open a version 2 project or **File → Open synthetic wiring example**. For a
version 1 project, use **File → Convert v1 project to v2…** to save a copy.
Select `baseline` in the wiring example and choose **Measurements → Attach
heater sweep from CSV…**. Open `heater_mxc.csv`, check the proposed changes
in **Review measurement import**, then choose **Apply**.
The stage must exist. Installation, configuration and operating state IDs
must match any IDs already set on the scenario. When a study already has a
fit, a new sweep creates a working copy and keeps the prior response.

Choose **Measurements → Review fit or estimate temperature…**. Each
prediction error is the measured temperature minus the prediction. If a
prior response covers the same held-out loads under matching conditions,
CryoOpt shows its predictions and errors alongside the new ones. For a
mixing chamber, a strictly increasing incremental capacity table can also
supply a baseline when the operating and baseline configurations match,
the held conditions agree and the zero reference matches a source condition
or the baseline ID. A fixed operating temperature or a total cooling curve
alone cannot establish the baseline.

Select `mxc_affine` and **Apply fit to a copy**. The new scenario keeps
the source, data, calibration split and selected model together. Changing
the accepted data requires a new fit. Reopen **Review fit or estimate
temperature…** on the copy, enter **2** in the added-power field (µW),
confirm the conditions and choose **Estimate temperature**. The sample
predicts **14 mK** with a held-out root mean square error of **0.158 mK**.
For a plate enter both loads in watts. Predictions outside the measured
ranges are rejected.

The temperature estimate answers a separate question from the heat budget.
The heater can be off while wires and other sources still heat the stage.
That background is already present in the response at zero added power.
Accepting a fit leaves the prescribed temperatures and cooling curves alone.
Replace a total cooling curve only with data establishing total cooling power.

Save the completed project, select the calibrated copy and analyze it.
**Export → Sealed result JSON…** saves the run, including the study and
input snapshot. Use **Export → CSV and static figure bundle…** for
`study_results.csv`. A local draft keeps the readings and study setup so
you can reopen the fit summary before a full run is possible.

## Prepare a sweep

Use one row per reading. Include `role` (`calibration` or `holdout`) and
`temperature_K` or `temperature_mK`. Either supply a unique `point_id` on
every row or omit that column. On the first row supply `dataset_id`,
`stage_id`, `installation_id`, `operating_configuration_id`,
`operating_state_id`, `conditions`, `zero_reference` and `source`. Leave
these cells empty below or repeat the same values. Separate multiple
conditions with `|`. Give each sweep a new dataset ID.

- For a mixing chamber use `power_uW` or `applied_power_uW`. Use at least
  two distinct calibration powers for a straight-line or square-root fit.
- For [heater_plate.csv](../../src/cryoopt/resources/heater_plate.csv) use
  `q50_W` and `q4_W` and vary the two plate loads independently. An additive
  fit needs at least three independent calibration combinations. A bilinear
  fit needs at least four. The power suffixes can be W, mW, uW, nW or pW.

Reserve at least one independent reading for a check. Without one, the app
can fit a response but cannot report held-out error. The results apply to
the measured installation, conditions and power reference.

## Update temperatures or add stages

Select the destination scenario. **Measurements → Update stage temperatures
from CSV…** uses [stage_temperatures.csv](../../src/cryoopt/resources/stage_temperatures.csv)
with `stage_id` and one of `temperature_K` or `temperature_mK`. Use one row
per existing stage. Temperatures must be positive, fit the cooling curve
and decrease along connected cable routes within the material data ranges.

**Add stages from CSV…** also requires a `name` and a `role` of
`refrigerated_stage` or `boundary_reservoir`. Use fresh IDs. IDs begin and
end with a lowercase letter or digit and can contain periods, hyphens and
underscores. If a new draft has no scenarios, this action creates `nominal`.

## Add heat loads

Choose **Measurements → Add heat loads from CSV…**. The
[heat_loads.csv sample](../../src/cryoopt/resources/heat_loads.csv) uses
one unique `source_id` per row plus `kind`, `stage_id`, `source` and
`conditions`. Fill only the fields that apply to the selected kind.

| Kind | Fields | How CryoOpt counts it |
| --- | --- | --- |
| `fixed` | `power`, `unit` | One fixed input |
| `measured` | `power`, `unit` | Measured input under the given conditions |
| `per_line` | `power`, `unit`, `count` | Power per line times the positive whole number of lines |
| `electrical` | `power`, `unit` | Measured average real power |
| `dc_i2r` | `current`, `current_unit`, `resistance`, `resistance_unit`, `duty_factor` | Current squared times resistance times duty factor |
| `dc_vi` | `voltage`, `voltage_unit`, `current`, `current_unit`, `duty_factor` | Voltage times current times duty factor |

Power units range from W to fW. Use A through pA, V through nV and ohm,
kohm, Mohm, mohm or uohm. Duty factors are fractions from 0 to 1.
`origin_kind` can identify a measurement (`measured`), `sourced_estimate`
or `engineering_assumption`. By default `measured` and `electrical` rows
are measurements and other rows are assumptions. A local load's optional
`category` defaults to `payload`.

Use a refrigerated stage ID. For electrical loads, `4k:0.75|mxc:0.25`
sends three quarters of the heat to 4 K and the rest to the mixing chamber.
Fractions must sum to one. For an incremental cooling curve, indicate
whether each load was already present at that stage when the baseline
was measured. CryoOpt keeps the full heat ledger but only compares added
heat with the incremental cooling power. If the curve was added later,
choose **Measurements → Classify unassigned baseline loads…**.
