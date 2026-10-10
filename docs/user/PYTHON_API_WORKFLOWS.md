# Python API workflows

Python and the CLI use the same functions to validate a project, analyze
a scenario, compare designs and export results. Check the status and
diagnostics before using an estimate.

## Validate and analyze

Run this example from the repository root after installation:

```python
from pathlib import Path

from cryoopt import AnalysisRun, analyze_project_file, validate_project_file

project = Path("examples/first_slice/project.json")
validation = validate_project_file(project)
print(validation.status.value)

outcome = analyze_project_file(project)
if not isinstance(outcome, AnalysisRun):
    raise RuntimeError(outcome.diagnostics)

assert validation.input_fingerprint == outcome.input.project_fingerprint
stage = outcome.stage_balances[0]
print(stage.stage_id, stage.cooling_required_w, stage.margin_w)
print(outcome.status)
```

`validate_project_file` does not evaluate a scientific model.
`analyze_project_file` returns either an immutable `AnalysisRun` or a
`ValidationReport`; invalid scientific input is a typed outcome rather than a
normal traceback.

### Installed synthetic reference

This example also works outside a source checkout, using the small synthetic
project included in the package:

```python
from cryoopt import (
    AnalysisRun,
    analyze_project_bytes,
    load_reference_project,
    reference_project_bytes,
    validate_project_bytes,
)

data = reference_project_bytes()
project = load_reference_project()
validation = validate_project_bytes(data)
run = analyze_project_bytes(data)
if not isinstance(run, AnalysisRun):
    raise RuntimeError(run.diagnostics)

print(project.project_id, validation.status.value)
stage = run.stage_balances[0]
print(stage.cooling_required_w, stage.margin_w)  # 0.004 W, 0.001 W.
```

These are analytical fixture values, not measured refrigerator performance.

### Version-two projects

Version 2 adds optional system-specific studies without changing this analysis
entry point. Existing version 1 projects remain supported:

```python
from pathlib import Path

from cryoopt import (
    AnalysisRunV2,
    analyze_project_file,
    convert_project_v1_to_v2,
    read_system_project,
    write_system_project,
)

original = read_system_project(Path("examples/first_slice/project.json"))
converted = convert_project_v1_to_v2(original)
write_system_project(Path("out/project-v2.json"), converted)

outcome = analyze_project_file("out/project-v2.json")
if isinstance(outcome, AnalysisRunV2):
    print(outcome.study_results)  # Empty until a study is requested.
```

See [System-specific studies](STUDIES.md) for the inputs, statuses and
limits of the optional calculations.

## Optimize supplied designs

Each candidate uses the same version 2 analysis. The problem identifies
its input projects by their scientific fingerprints. Generate a matching
problem and project with the [cable-count example](../../examples/optimization/README.md).

```sh
python examples/optimization/build_count_example.py out/count-example
```

The example below saves the study, reopens it and exports the result.

```python
from pathlib import Path

from cryoopt import (
    expected_input_refs,
    export_optimization_study,
    load_optimization_catalogs,
    load_optimization_study,
    load_pinned_bundled_catalogs,
    read_optimization_problem,
    read_system_project,
    run_optimization,
    save_optimization_study,
)

problem = read_optimization_problem("out/count-example/problem.json")
source_path = Path("out/count-example/project.json")
project = read_system_project(source_path)
reference = expected_input_refs(problem)[0]
inputs = {reference.project_fingerprint: project}
source_paths = {reference.project_fingerprint: source_path}
bundled_files = {}  # Exact (catalog_id, version) -> JSON path, if required.
bundled = load_pinned_bundled_catalogs(problem, inputs, bundled_files)
registry = load_optimization_catalogs(
    problem, inputs, source_paths, base_registry=bundled
)
study = run_optimization(
    problem,
    inputs,
    catalog_registry=registry,
    source_paths=source_paths,
    bundled_catalog_paths=bundled_files,
)
save_optimization_study("out/saved-study", study)
reopened = load_optimization_study("out/saved-study")
print(reopened.result.selected_candidate_id)
export_optimization_study(reopened, "out/study-export", include_pdf=True)
```

Install `cryoopt[pdf]` before running the final line with `include_pdf=True`.
Otherwise, omit `include_pdf` to export the JSON and CSV results without a PDF.
Check `reopened.result.completion_status` before using the selected ID: a
`complete_unverified` study preserves failures from choices with no checkable
forward run, but deliberately has no selected design or Pareto frontier. Resolve
the failure and rerun to obtain a verified ranking.

For authored mode, supply every pinned alternative in the mapping. A wrong
fingerprint, changed workload, missing referenced run, or unsealed result edit is
rejected. The
selected design is best only among the supplied, eligible choices under their
stated assumptions. Verify the design on your system. The saved
study directory is the shared source for the CLI, desktop, and export views.
For catalog-backed projects, `source_paths` lets CryoOpt read exact local files;
`bundled_files` must contain every explicitly pinned bundled catalog. Saving
archives those catalog snapshots. A deterministic invalid choice can appear
beside a verified winner; a materialized choice that lacks a forward run instead
causes selection to be withheld. Saved hashes check internal consistency, not
authorship.

For a project with multiple scenarios, select one explicitly:

```python
multi_scenario_project = Path("examples/golden/gld_002/project.json")
run = analyze_project_file(
    multi_scenario_project,
    scenario_id="ideal-intercepts",
)
```

## Rank heat contributors at a stage

```python
from cryoopt import rank_stage_contributors

for breakdown in rank_stage_contributors(outcome, "stage-4k"):
    print(breakdown.stage.known_heat_in_subtotal_w)
    print(breakdown.required_contributions_complete)
    for row in breakdown.rows:
        print(row.incoming_rank, row.contribution.owner_id,
              row.direction, row.signed_heat_w)
```

Ranks order positive incoming heat from largest to smallest, using unrounded
watts and contribution IDs to break exact ties. Outgoing heat, zero heat, and
unavailable contributions remain visible but unranked. Unavailable heat is
`None`, not zero. Separate cable segments remain separate rows, even when they
belong to the same cable. Each row retains its original contribution and status.

If required contributions are missing, the known subtotal and ranking describe
only the available inputs, not a complete budget. Missing cooling-capacity data
does not discard known heat contributions; inspect the stage status separately.
Omit `stage_id` to return every refrigerated stage in the run's order. An unknown
stage ID raises `ValueError`. Ranking does not change the saved run or calculate
new physical results.
The ranking covers the full heat-flow ledger, including baseline loads that an
incremental cooling curve may exclude. Their classification remains in
`row.contribution.capacity_accounting`. Required-contribution completeness
does not imply that stage totals or cooling-capacity calculations succeeded.

## Compare named scenarios

```python
from cryoopt import ScenarioDiff, compare_project_file

diff = compare_project_file(
    "examples/golden/gld_002/project.json",
    baseline_scenario_id="ideal-intercepts",
    scenario_ids=("ideal-intercepts", "single-cable"),
)
if not isinstance(diff, ScenarioDiff):
    raise RuntimeError(diff.diagnostics)

print(diff.status.value)
for row in diff.metrics:
    print(row.scope.value, row.metric_id.value, row.cells)
```

An `incomplete` result can still retain valid thermal deltas when an
optional metric is unavailable. Inspect cell statuses and diagnostics instead of
treating incompleteness as a software crash.
For otherwise comparable project-backed scenarios, different written
capacity-source or held-constant conditions at a shared stage produce
`COMPARISON_CAPACITY_CONDITIONS_DIFFER`. The result may still be `complete`:
its deltas are differences between supplied scenarios, not values normalized to
the same source conditions. The low-level in-memory thermal-budget adapter has
no sealed input snapshot and does not establish those conditions.

## Persist and export a sealed run

```python
from pathlib import Path

from cryoopt import (
    AnalysisRun,
    analyze_project_file,
    export_result_file,
    verify_export_bundle,
    write_analysis_run,
)

outcome = analyze_project_file("examples/first_slice/project.json")
if not isinstance(outcome, AnalysisRun):
    raise RuntimeError(outcome.diagnostics)

run_path = Path("out/first-slice-run.json")
bundle_path = Path("out/first-slice-export")
write_analysis_run(run_path, outcome)
manifest = export_result_file(
    run_path,
    bundle_path,
    figure_formats=("png", "svg"),
)
assert verify_export_bundle(bundle_path) == manifest
```

Writers reject invalid files and use atomic replacement where applicable.
Export requires a new or empty destination and refuses to replace a nonempty
directory.

The export bundle includes `stage_contributors.csv` with the same ranking,
signed heat, completeness flags, and statuses. The lower-level `run_csv_files`
function returns the base tables; the full export service adds this
ranked view.

## Bytes and catalog inputs

The matching `*_bytes` functions accept bounded in-memory JSON and a
`source_name`. File-based calls automatically resolve exactly pinned local
catalogs confined beneath the project directory. In-memory calls that reference
external catalogs require an explicit `CatalogRegistry`; they never search the
filesystem implicitly.

```python
from pathlib import Path

from cryoopt import load_catalog_file, validate_project_bytes
from cryoopt.catalogs import CatalogRecordEntry, CatalogRegistry, CatalogSnapshot

catalog = load_catalog_file(Path("examples/golden/gld_009/catalog.json").read_bytes())
snapshot = CatalogSnapshot(
    catalog.manifest,
    tuple(
        CatalogRecordEntry(item.record, item.review_decision)
        for item in catalog.records
    ),
)
registry = CatalogRegistry((snapshot,))
report = validate_project_bytes(
    Path("examples/golden/gld_009/project.json").read_bytes(), catalog_registry=registry
)
```

The project must pin that exact catalog manifest and record identities; a
registry does not bypass data, domain or registry checks.

Root-package imports documented here and the named `cryoopt.catalogs` surface
are supported for the alpha. Other `cryoopt.application`, `cryoopt.analysis`,
and `cryoopt.io` internals are not a compatibility promise unless re-exported
from `cryoopt`.
