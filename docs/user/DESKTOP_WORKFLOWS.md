# Desktop workflows

CryoOpt Alpha v0.1.0a5 uses the same calculations in the desktop app, CLI and
Python package. The window title shows the release and the open project.
Choose **About CryoOpt** in the Help menu or the CryoOpt menu on macOS
to check your version.

## Install and launch

On macOS, stock Qt 6.11.2 has known accessibility issues. The Apple silicon
0.1.0a5 disk image includes fixes for reading selected diagnostics and
reopening studies. A source install leaves Qt unchanged. The
[desktop build guide](../../tools/desktop/README.md) explains how to apply
both fixes using the Mac Qt source ZIP.

The ordinary source-install commands, with Python 3.12 or 3.13, are:

```console
python -m venv .venv
source .venv/bin/activate
python -m pip install ".[desktop]"
cryoopt-desktop
cryoopt-desktop examples/first_slice/project.json
```

Use `pip install -e ".[desktop]"` for an editable development installation. The
equivalent module launcher is `python -m cryoopt.gui.app`. Plain `pip install .`
remains a headless installation.

Linux needs Qt system libraries; the [desktop build guide](../../tools/desktop/README.md)
provides the separate test-image workflow, standalone build commands, dependency
notices and limitations. An offscreen/Xvfb test is not native desktop evidence.


## Open or build a system

1. Choose **File → Open** for your own project or **Open synthetic example**
   for the simple 4 K example.
2. Choose a scenario, stage, path, cable or load in the System Builder tree.
   **Edit…** opens nested fields; **Up** returns to their parent.
3. **Add value…** and **Add item** offer explicit types. **Options** can remove a
   field, inspect nested fields or apply a displayed schema default.
4. Enter stable IDs, values, units, applicability conditions and source data.
   Missing fields, explicit nulls and invalid numeric text remain distinct.
5. Choose **Analysis → Validate**. Select a diagnostic to read its full context
   and remedy. Enter focuses its field, or the nearest available parent.

**New** starts an incomplete draft; it does not guess a refrigerator. Defaults
are not silently substituted while typing. List order does not change stable
IDs. Undo/redo keeps a bounded history without discarding the current draft.

### Import a cooling-power curve

In the System Builder, choose a refrigerated stage and open **Capacity**, then
its inline **Record**. Choose **Import CSV…** beside **Capacity model**. Use a
comma-separated UTF-8 file with two columns. For example, a file with synthetic
values might look like this:

```csv
temperature_mK,capacity_uW
15,10
20,20
30,45
```

Temperature headers accept `temperature_K` or `temperature_mK`. Cooling-power
headers accept `capacity_W`, `capacity_mW`, or `capacity_uW`. You can also use
`cooling_power` in place of `capacity`. Provide at least two rows in increasing
temperature order.

Importing sets the curve in one undoable edit. If a capacity model already
exists, CryoOpt asks before replacing it. Check that the record's source,
operating conditions, and total-versus-incremental capacity basis apply to your
CSV. Then validate the project before analysis.

### Custom cables and catalogs

Inline records expose cable constituents, geometry, material curves, segments,
thermal intercepts and optional electrical/mass properties. Standard construction
types and custom composites are supported. See [Custom cables](CUSTOM_CABLES.md).
A product label such as UT-085 or NbTi does not supply an assumed property set.

Catalog references require exact IDs, versions, record identities and manifests.
References and manifests are editable; there is no online vendor browser.
Local resources resolve beneath the project folder. An unsaved draft can use
the opened project's folder without writing a temporary project. **Save As**
checks catalogs relative to the destination; it does not copy them automatically.
To use the bundled conductor measurements in validation, analysis and scenario
checks, include the matching catalog manifest and material references.
See the [cable-data guide](CABLE_DATA.md) for its record IDs and measured limits.

### Compare two wiring layouts

1. Choose **File → Open synthetic wiring example**. The two scenarios use
   the same eight microwave lines and 24 DC wires in a five-stage dilution
   refrigerator. Only the assumed heat per microwave line at the mixing
   chamber differs.
2. Select `alternate-wiring` and choose **Analyze selected scenario**. The
   mixing chamber can handle the alternate layout's 3.22 µW of heat against
   3.50 µW of cooling, but the 8% reserve falls below its required 25% target.
3. Choose **Compare scenarios**, select both scenarios, and set `baseline` as
   the baseline. In the stage summary, look for the drop from 48% to 8% reserve
   at the mixing chamber. The other stages have the same heat budgets in both
   scenarios.
4. Use **Export → CSV and static figure bundle** and choose an empty folder,
   or use **Report → Compose report** to review and export a PDF. Use
   **File → Save project** to keep a separate editable copy of the example.

The temperatures, cooling capacities and heat loads are synthetic practice
inputs. The line counts are held fixed in both scenarios, and the
example supplies no measured or assumed electrical performance.

## Analyze and compare

Choose the scenario in the top selector, then **Analyze selected scenario**.
**Compare scenarios** requires an explicit selection and baseline. Failed
scenarios remain visible; an unavailable delta is not zero.

The Results tab opens with a compact summary of recorded requirements and checks,
then offers stage loads, capacity basis, margins and reserve targets/status.
Capacity-feasible does not mean a declared reserve requirement passed. Unknown
checks stay unavailable. Known capital totals and their comparable differences
remain visible when operating or ownership costs cannot be calculated.

The Results tab also provides directed heat flow, stage budgets, cooling data, cable
contributions and scenario differences where applicable. Each view has an exact source
table, status text and source details. Cooling plots show authored knots/domain
and the saved operating point, not a newly evaluated curve.

Select a chart metric and K or mK for temperature display. The chart and table
use the same displayed values; original values/units remain in source details.
Display choices do not change the calculation or its identity. Zero, unavailable,
outgoing, incomplete, screening-only and unreviewed results stay distinct.

If the chart document cannot load or its browser process stops, the Chart tab
shows an error and offers **Retry chart**. Retry reloads the same local document;
it does not rerun analysis or save a project. The **Table** tab keeps the exact
result values available. “Chart document loaded” confirms the page loaded, not
that every graph has finished drawing.

The **Show details** checkbox shows the full status and notices above the table.
At small window sizes or large text sizes, uncheck it for more table space. Hidden
details are not removed from the result, and are shown again for a new result.

Work runs in the background. **Discard pending result** acknowledges cancellation
immediately, but an already-running calculation may finish before its result is
discarded. Editing marks old results stale; they remain inspectable but cannot
be exported as current. File publication cannot be cancelled once it starts.

## Reports and exports

Choose **Report → Compose report** after analyzing a scenario, comparing
scenarios or optimizing a design. CryoOpt leaves researcher-authored text out
unless you choose **Yes**. It also omits raw catalogs, local paths and detailed
diagnostic context. Check names and notes for private information before sharing.

Run and scenario reports have twelve sections. Optimization reports have four.
The header shows the number of sources, temperature units, figure settings and
whether you included authored text. Input tables keep the original units.

- In **Identity and status**, open **Tables** for a summary of the results.
- Choose **Reference figures** to inspect a chart at Fit, 100%, 150% or 200%.
  **Exact values** shows the numbers behind the chart.
- Open **Sources** for the report checksum, export limits and source records.
  **Source audit** links reported values to their locations in the source files.

Use **Report → Export current PDF** to save the report. The **Export** menu
also saves results as JSON, full-precision CSV tables or a selected chart as
PNG, SVG or offline HTML. Run exports can include PNG and SVG figures.
Scenario exports contain CSV files only. You can export a scenario chart
separately.

Choose an empty directory for a set of tables. CryoOpt asks before replacing
a file and protects the open project. If the project or result changes while
you choose a destination, start the export again.

## Optimize bounded choices

Save a version-two project with at least one required operating case and a cable
assembly, then choose **Analysis → Optimize cable choices**. Choose explicitly
supplied cable constructions and whole-number counts, a required case and stage,
and whether to minimize cooling load or maximize margin. The search checks the
unchanged workload and runs the normal analyzer for each allowed combination;
it does not invent cable properties or relax channel requirements. If a choice
uses a bundled catalog, the app asks for its exact pinned JSON snapshot.

The Results tab shows every candidate, its outcome and blocking reason, plus
the selected feasible design and linked forward runs. **File → Save optimization
study** creates a portable directory with the problem, inputs, catalog
snapshots and verifiable runs. **File → Open saved optimization** verifies that
directory and shows its saved result without recalculating; authored-design
and Pareto studies created through Python or CLI can also be opened. The
desktop form does not yet author those broader problem types. **Export →
Optimization tables and report** writes the current study's CSV, compact
report/PDF and Pareto figure where applicable.
If a materialized choice fails before producing a verifiable forward run, the
app can save and export the study as `complete_unverified`. Its failure details
remain visible, but it withholds the winner and Pareto frontier even when other
choices succeeded. Resolve the failure and rerun before treating the search as
a recommendation. A verified selection is still only the best among supplied,
eligible choices, not certified hardware advice.

## Save, recover, upgrade and remove

**Save project** validates and atomically writes supported schema 1 or 2. Failed writes preserve
the previous file. A conflicting external edit is rejected; reopen it or select
another destination. **Save local draft** writes a separate `.cryodraft`, including
invalid form text; it does not certify a valid project.

Dirty sessions also get best-effort private recovery copies in the OS per-user
application-data folder. **Inspect recovery copies** lists their actual paths
and offers recover, view differences or explicit discard. Recovery opens an
editable copy and never overwrites its source. Storage is bounded to 20 records;
full storage does not silently remove old work. Corrupt/unsupported copies are
rejected and left intact for inspection. Recovery is not a substitute for saving
or backups. Closing prompts for unsaved work and running operations.

Schema 1 and 2 are supported. Unknown/future versions are rejected. The
explicit schema-1-to-2 converter writes a separate project; it does not
silently migrate the open file.

To upgrade, back up projects, quit the app and install the chosen wheel/checkout
in an isolated environment. Keep the previous environment until your projects
open, validate and reproduce expected results. Replace a standalone app's whole
bundle, retaining the old copy for rollback. Uninstall by removing only that
chosen application/environment. Project and recovery files are separate and
are not implicitly erased.

## Keyboard and support

Menus show the platform's shortcuts for New/Open/Save, Undo/Redo, Validate,
Analyze, Compare and reports. Tab/Shift+Tab navigate controls; Enter activates a
diagnostic. Escape discards a pending result when available. All charts have
keyboard-accessible tables; report figures have exact-value tables too.
Use arrow keys within tables; Tab/Shift+Tab leave a table for another control.

**View → Diagnostics** (Ctrl+D) shows or hides the diagnostic panel; new
diagnostics show it automatically. Operation and recovery messages are read-only
text fields: focus them and use the arrow, Home or End keys to read long messages
without expanding the window. The result details area also supports scrolling
with the keyboard.

For a bug report, provide CryoOpt/Python/OS versions, the action, diagnostic code
and a minimal shareable project. Remove private paths and data before sharing a
project, draft, traceback or report. State whether the problem occurred in a
source installation, standalone bundle or virtual display.

## CSV workflows

- [Stage temperatures, heat loads and heater sweeps](MEASUREMENTS.md)
- [Wiring and materials CSV](WIRING_CSV.md)
