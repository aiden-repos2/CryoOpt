# Command-line guide

CryoOpt's headless interface validates projects, analyzes one explicit scenario,
compares named scenarios, evaluates bounded design choices, and exports frozen
results. Install the package from the repository root:

```console
python -m pip install .
```

If you want PDF optimization reports, install the declared `pdf` extra instead:

```console
python -m pip install ".[pdf]"
```

The base install supports analysis, optimization and exports to CSV, PNG
and SVG. Only PDF output needs the extra package.

For library use, see [Python API workflows](PYTHON_API_WORKFLOWS.md).

## Commands

```text
cryoopt validate PROJECT [--output REPORT.json] [--compact]
cryoopt analyze PROJECT [--scenario ID] [--output RUN.json] [--compact]
cryoopt compare PROJECT --baseline ID [--scenario ID ...]
                [--output DIFF.json] [--compact]
cryoopt export RESULT.json --output DIRECTORY
               [--figures none|png|svg|both]
cryoopt optimize PROBLEM --project PROJECT [--project PROJECT ...]
                 [--catalog PINNED_CATALOG.json ...]
                 --output NEW_DIRECTORY
cryoopt export-optimization STUDY --output NEW_DIRECTORY
                            [--figures none|png|svg|both] [--pdf]
```

`validate` checks bounded strict JSON, schemas, units, references, catalog pins,
and normalization. It emits a `ValidationReport` and never evaluates a scientific
model.

`analyze` emits an immutable `AnalysisRun`. `--scenario` may be omitted only when
the project contains exactly one scenario. For a multi-scenario project, supply
an existing scenario ID.

`compare` analyzes and compares at least two unique scenarios. With no
`--scenario` flags it selects every scenario. Otherwise repeat `--scenario` for
each selected ID; the `--baseline` ID must be in that set. A structurally valid
but incomplete or incompatible scenario diff is still emitted and returns exit 6.
If two cooling curves use different source conditions at the same stage,
CryoOpt reports `COMPARISON_CAPACITY_CONDITIONS_DIFFER`. The command can still
finish with exit 0. CryoOpt subtracts the values as supplied. Check the
conditions before attributing a difference to the design. The low-level
thermal budget alone does not include those source conditions.

The warning appears in `comparison_diagnostics.csv` and in the
`capacity_condition_warning_code` column of `comparison_metrics.csv`.

`export` accepts a saved run or scenario diff in JSON. Its destination must
be absent or an empty directory; a nonempty directory is preserved and rejected.
Run exports support PNG, SVG, or both for the heat-budget, stage-margin, and
contribution figures. `none` is the default. Scenario diffs accept
only `none`.

`optimize` reads a version-one optimization problem and every version-two
project it pins. Repeat `--project` once per authored alternative; generated
cable mode needs one source project. The command checks each scientific
fingerprint before evaluation and saves a portable directory containing
`problem.json`, `result.json`, `inputs/`, verifiable `runs/`, and exact bundled
catalog snapshots when used. Its output
directory must not already exist. Standard output is a short JSON summary with
the attempted/feasible counts, runless-failure count, and selected or Pareto
candidate IDs. A completed
study with no feasible option is still a successful search, not a recommendation.
If a project or cable choice pins a bundled catalog, pass its exact JSON snapshot
with `--catalog` for each distinct pinned catalog. Missing, extra, duplicate, or
hash-mismatched snapshots are rejected. Local project-relative catalogs are
loaded from their declared paths beside the source projects.
If a materialized choice fails before producing a verifiable forward run, the
study is saved as `complete_unverified`. Its failure details remain available,
but no winner or Pareto frontier is reported, even if other choices succeeded.
Fix the failure and rerun before treating the search as a recommendation. A
`complete` study can select only eligible choices with linked runs. Saved
checksums can detect changes to a study. They cannot identify its author.

The original v0.1 analysis services are synchronous. The optimization Python
service additionally accepts a cancellation callback; the CLI runs to completion.

`export-optimization` opens and verifies a saved optimization study directory,
then writes a separate derived export directory. It does not rerun the forward
models. The export contains all-candidate and linked-run CSV files, a compact
four-section report in JSON, an optional PDF (`--pdf`), and optional PNG/SVG
Pareto figures for studies with two or three objectives. A single-objective
study must use `--figures none`. Install `cryoopt[pdf]` before using `--pdf`;
without that optional dependency, omit the flag. The dedicated `manifest.json`
identifies the problem/result fingerprints and checksums for every file. Keep
the original study directory: the derived export links to its run hashes but
does not copy private project and run JSON into the export. A completed study
with no eligible candidate exports an empty solution table rather than a
fallback recommendation. A `complete_unverified` study can export its candidate
diagnostics, but has an empty solution table and no asserted Pareto frontier.
If a figure was requested, it explicitly says selection was withheld instead
of drawing a front; the PDF report omits the Pareto figure.

Successful and handled runtime outcomes write exactly one JSON result or typed
error envelope to standard output. For `validate`, `analyze`, and `compare`,
`--compact` changes JSON whitespace only. Their `--output` files are written
atomically and may not overwrite the source project. Command-syntax errors use
argparse's standard error output.

Output-size and serialization failures return exit 7 with an explanatory message.
Existing output files are preserved if the output exceeds the size
accepted by its reader.

## Reference examples

Validate and analyze the
[single-scenario analytical fixture](../../examples/first_slice/project.json):

```console
cryoopt validate examples/first_slice/project.json --compact
cryoopt analyze examples/first_slice/project.json \
  --output out/first-slice-run.json --compact
```

The [GLD-009 project](../../examples/golden/gld_009/project.json) demonstrates
automatic loading of an exactly pinned local catalog next to its project file:

```console
cryoopt validate examples/golden/gld_009/project.json --compact
cryoopt analyze examples/golden/gld_009/project.json \
  --scenario applicable-control --compact
```

To use the bundled conductor measurements, reference the catalog in your
project. The [cable data guide](CABLE_DATA.md) lists the material IDs,
measured temperature ranges and limitations.

Compare the like-for-like total-heat-lift pair in
[GLD-010](../../examples/golden/gld_010/project.json). Repeating `--scenario`
selects only that pair instead of all four fixture scenarios:

```console
cryoopt compare examples/golden/gld_010/project.json \
  --baseline total-a-reference \
  --scenario total-a-reference \
  --scenario total-b-payload-plus \
  --output out/total-lift-diff.json --compact
```

Export a run with raster and vector figures, or a scenario diff as CSV:

```console
cryoopt export out/first-slice-run.json \
  --output out/first-slice-export --figures both
cryoopt export out/total-lift-diff.json \
  --output out/total-lift-export --figures none
```

Use a new or empty export directory when repeating these examples.

After saving an optimization study, export its result without another search:

```console
cryoopt export-optimization out/optimization-study \
  --output out/optimization-export --figures svg --pdf
```

For a one-objective study, omit `--figures svg` or pass `--figures none`.

For a reproducible optimization from documented inputs, follow the
[synthetic cable-count walkthrough](../../examples/optimization/README.md). It
generates a version-two project and its exact fingerprint-pinned problem, runs
the CLI, and checks the four candidate outcomes against hand calculations.

## Exit codes

| Code | Outcome |
|---:|---|
| `0` | Calculation completed. an infeasible analysis or a completed optimization with no feasible candidate is still a successful evaluation. |
| `2` | Command syntax or option error. |
| `3` | Invalid project or result, invalid scenario selection, or mismatched optimization input. |
| `4` | Required catalog or file resource could not be resolved. |
| `5` | Analysis is incomplete, screening-only, out of domain, heating-required, or indeterminate at zero capacity. |
| `6` | The scenario diff is incomplete or incompatible. |
| `7` | Output destination, serialization, write, figure-rendering, or export error. |
| `10` | Unexpected internal defect. |

Warnings and unreviewed evidence do not change exit 0 when the requested
calculation is otherwise complete and applicable. Check the separate calculation,
applicability, evidence and feasibility statuses in the result.

## Integrity and exports

A run saves the project, the selected scenario, model versions, catalog
records and numerical settings. A scenario diff links each outcome to a
run or validation report. See `comparison_bases.csv` for the settings
behind each outcome.

CryoOpt checks the saved file when it opens it. The file checksum covers
the full record, while the scientific fingerprint excludes timestamps,
execution IDs and environment details. Two runs can therefore have the
same numerical result even when the files differ.

Export reads the saved values without rerunning the models. CSV tables
preserve precision, SI units, IDs, statuses and diagnostics. Each entry in
`manifest.json` lists a file, its media type, size and checksum.

Run bundles include `stage_contributors.csv`: a per-stage ranking of positive
incoming heat, followed by outgoing, zero, and unavailable contributions. Only
incoming heat receives a rank. Blank heat cells mean unavailable, not zero;
known subtotals and completeness flags prevent a partial ranking from appearing
to be a complete budget. Each cable segment keeps its own row. The original
stage and contribution statuses remain in the table.
Stages without contributions have no ranked rows; their summary remains in
`stages.csv`.
Ranks describe the full heat-flow ledger, even when capacity is compared only
against incremental loads. This includes heat already covered by a capacity
curve's baseline; inspect `stages.csv` and `contributions.csv`'s
`capacity_accounting_json` for the capacity check. Required-contribution
completeness does not itself mean that totals or cooling-capacity data are
available.

New runs also include the original catalog records they use.
Readers use them to distinguish nested references from inline materials with
identical properties. Older version-1 runs without these payloads remain readable
when their original reference reconstruction is unambiguous.

Local catalog files are bounded and parsed as strict JSON. Their resolved paths
must remain under the project directory, and their manifest identity, version,
licensing/evidence expectations, and canonical content hash must match the
project pin. A positive registry decision permits use; it does not by itself
make the data scientifically validated.

## Scientific limitations

CryoOpt currently provides steady-state lumped conceptual calculations, not CFD,
finite-element analysis, a manufacturer guarantee, or certified refrigerator
performance. The repository fixtures are synthetic analytical checks. Model
cards and much of the packaged evidence remain draft, unreviewed, or
`not_assessed`; a numerically complete result does not upgrade that evidence.

Use applicable measurements or source records for the exact cable, material,
capacity configuration, temperature, and frequency conditions. CryoOpt rejects
unsupported extrapolation and exposes incomplete, screening-only, or
out-of-domain results rather than silently filling gaps.

For wiring inputs, see [Custom cable records](CUSTOM_CABLES.md).
