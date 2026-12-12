# File formats and compatibility

Use Python 3.12 or 3.13. Results are conceptual estimates.

## Python names in the alpha

Use `ScenarioDiff` for the result of comparing scenarios and `export_result_file`
to export a saved run or diff. The earlier imports and keyword arguments
still work. The JSON field names and CSV filenames stay the same, so existing
scripts can read both versions. The [Python guide](PYTHON_API_WORKFLOWS.md)
shows how to inspect the result and check an export.

## Saved files

The [measurement workflow](MEASUREMENTS.md) adds optional version 2 fields for the selected response and the identity of its source data. Older readers may reject a calibrated copy. Keep the original project when exchanging files with older installations. A stage-only draft uses the local draft format until the complete project validates.

| File | Versions read | Version written or produced | Change rule |
|---|---|---|---|
| Project | 1, 2 | Same version as the typed project being saved | Explicit, non-destructive 1-to-2 conversion; no automatic downgrade. |
| Validation report | 1, 2 | Valid project 1 → report 1; valid project 2 → report 2. Invalid or resource-error input can produce report 1 even when it declares project 2. | A failed parse has no valid v2 project snapshot from which to construct a v2 report; inspect `project_schema_version` separately. |
| Analysis run | 1, 2 | Matches the analyzed project | Immutable result with checked source and result identities. |
| Scenario diff | 1, 2 | Matches its project | Each saved diff is checked for internal consistency. |
| Catalog JSON / CSV exchange | Published catalog-v1 JSON shape; CSV exchange 1 | Same JSON shape / CSV exchange 1 | JSON has no document-version field: `manifest.catalog_version` is the data revision. CSV metadata has `exchange_schema_version=1`. Exact manifest and content pins are required. |
| Optimization problem/result/study | 1 | 1 | A saved study pins its problem, inputs and linked runs. Newer readers accept existing `complete` and `cancelled` studies; `complete_unverified` preserves runless failures without a selection. Older `0.1.0a3` readers may reject that newer v1 status. |
| Analysis export, reproducibility report, optimization export | 1 | 1 | Derived outputs do not change their source run or study. |

Version numbers identify document contracts, not measured accuracy. Unknown
future versions on explicitly versioned documents are rejected instead of
guessed; catalog JSON uses its strict shape and manifest pin rather than a
document-version discriminator. Some older version 1 scenario
files omit an explicit `comparison_schema_version`; the reader treats that
legacy omission as v1. This is not a general fallback for malformed version
fields. Schema files are in [`schemas/`](../../schemas/) and are generated from
the package's contracts.

Version 2 scenario results optionally record `capital_status` and `capital_delta`
separately from ownership costs. Earlier files still open
with their original identities; the purchase price difference appears as
**Not recorded** until the project is compared again. A supplied capital-price
difference requires matching currency and price year, independent of annual-cost
completeness, ownership horizon or operating capability. It is not an
equivalent-capability savings claim. Ownership-cost eligibility is unchanged.

Version 2 operating cases now accept `reserve` in `required_study_constraints`.
The corresponding run optionally records `required_reserve_thresholds`, including
unknown thresholds as null values. Earlier projects and runs retain their
original behavior and identities when this mandatory check is absent. Older
readers may reject the new enum value or recorded field; no downgrade silently
removes a mandatory requirement.

The conversion function `convert_project_v1_to_v2` copies version-one project
intent into a new object, disables optional advanced studies by default, and
adds a migration record containing source/target versions, migration ID and UTC
time. Saving either project writes the version of that object. Keep the original
file when converting; no automatic reverse conversion is offered.

## Schemas and Python functions

The [schema registry](../../src/cryoopt/contracts/schema_registry.py) is the
exact list of 14 published JSON Schemas. The following table groups those
schemas by user workflow; it does not imply that every schema has a standalone
public file writer.

| Payload and schema files | Python entry points |
|---|---|
| [Project 1](../../schemas/project/v1.schema.json), [2](../../schemas/project/v2.schema.json) | `load_system_project`, `read_system_project`, `canonical_project_json`, `write_system_project`; explicit `convert_project_v1_to_v2`. |
| [Validation 1](../../schemas/validation/v1.schema.json), [2](../../schemas/validation/v2.schema.json) | `load_validation_report`, `validation_report_json`, `write_validation_report`; `read_validation_bytes` returns raw bytes. |
| [Run 1](../../schemas/run/v1.schema.json), [2](../../schemas/run/v2.schema.json) | `load_analysis_run`, `analysis_run_json`, `write_analysis_run`; `read_run_bytes` returns raw bytes. |
| [Scenario diff 1](../../schemas/diff/v1.schema.json), [2](../../schemas/diff/v2.schema.json) | `load_scenario_diff`, `scenario_diff_json`, `write_scenario_diff`; `read_diff_bytes` returns raw bytes. |
| [Catalog shape](../../schemas/catalog/v1.schema.json) | `load_catalog_file`, `read_catalog_file`, `canonical_catalog_json`, `catalog_content_hash`; `catalog_csv_files`, `load_catalog_csv`, `read_catalog_csv` handle the two-file CSV exchange. There is no root catalog-file writer. |
| [Optimization problem](../../schemas/optimization/problem/v1.schema.json), [result](../../schemas/optimization/result/v1.schema.json) | `read_optimization_problem`, `optimization_problem_json`, `run_optimization`, `save_optimization_study`, `load_optimization_study`. Results are verified as part of the study; no standalone result JSON reader/writer is promised at the root. |
| [Analysis export](../../schemas/export/v1.schema.json), [optimization export](../../schemas/optimization/export/v1.schema.json) | `export_result_file`/`export_result_bytes`, `verify_export_bundle`, `export_optimization_study`, `verify_optimization_export`. |
| [Reproducibility](../../schemas/reproducibility/v1.schema.json) | `compare_run_objects`/`compare_run_bytes`/`compare_run_files`, `load_reproducibility_report`, `reproducibility_report_json`, `write_reproducibility_report`. |

## Supported Python and command-line interfaces

The alpha supports the functions, types and exceptions in
[`cryoopt.__all__`](../../src/cryoopt/__init__.py) and the cable templates
and catalog tools in [`cryoopt.catalogs`](../../src/cryoopt/catalogs/__init__.py).
Import from these two packages. Internal modules may move.

See the guides for [analysis and saved results](PYTHON_API_WORKFLOWS.md),
[CLI commands](CLI_WORKFLOWS.md), [studies](STUDIES.md) and
[custom cables](CUSTOM_CABLES.md). Release notes will describe any API
changes. CryoOpt preserves the meaning of saved files. Converting a version 1
project to version 2 requires an explicit call to `convert_project_v1_to_v2`.

The CLI commands are `validate`, `analyze`, `compare`, `export`, `optimize`, and
`export-optimization`. Inspect each saved result's calculation, applicability,
evidence and feasibility statuses. Use source data that cover the exact
temperatures, configuration and operating conditions. CryoOpt does not fill
missing manufacturer properties or extrapolate beyond a supplied domain.

Report suspected software security issues through the reporting channel
in [`SECURITY.md`](../../SECURITY.md). External scientific accuracy feedback is
welcome but is distinct from a software security report.

## CSV workflows

- [Wiring and materials CSV](WIRING_CSV.md)
