# Command-line guide

CryoOpt's headless interface validates projects, analyzes one explicit scenario,
compares named scenarios, and exports a frozen run or scenario diff. Install the
development checkout from the repository root:

```console
python -m pip install -e ".[dev]"
```

For library use, see [Python API workflows](PYTHON_API_WORKFLOWS.md).

## Commands

```text
cryoopt validate PROJECT [--output REPORT.json] [--compact]
cryoopt analyze PROJECT [--scenario ID] [--output RUN.json] [--compact]
cryoopt compare PROJECT --baseline ID [--scenario ID ...]
                [--output DIFF.json] [--compact]
cryoopt export RESULT.json --output DIRECTORY
               [--figures none|png|svg|both]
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

`export` accepts a saved run or scenario diff in JSON. Its destination must
be absent or an empty directory; a nonempty directory is preserved and rejected.
Run exports support PNG, SVG, or both for the heat-budget, stage-margin, and
contribution figures. `none` is the default. Scenario diffs accept
only `none`.

The v0.1 application services are synchronous. They do not expose progress or
cancellation callbacks; downstream clients must not invent those semantics.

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

## Exit codes

| Code | Outcome |
|---:|---|
| `0` | Calculation completed. a complete, applicable but infeasible analysis is still successful. |
| `2` | Command syntax or option error. |
| `3` | Invalid project or result or invalid scenario selection. |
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
