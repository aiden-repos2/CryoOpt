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

For a project with multiple scenarios, select one explicitly:

```python
multi_scenario_project = Path("examples/golden/gld_002/project.json")
run = analyze_project_file(
    multi_scenario_project,
    scenario_id="ideal-intercepts",
)
```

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

## Bytes and catalog inputs

The matching `*_bytes` functions accept bounded in-memory JSON and a
`source_name`. File-based calls automatically resolve exactly pinned local
catalogs confined beneath the project directory. In-memory calls that reference
external catalogs require an explicit `CatalogRegistry`; they never search the
filesystem implicitly.

Root-package imports documented here are the supported v0.1 public surface.
Internal `cryoopt.application`, `cryoopt.analysis`, and `cryoopt.io`
modules remain implementation details unless an object is re-exported from
`cryoopt`.
