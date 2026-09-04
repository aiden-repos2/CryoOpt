# File formats and compatibility

Use Python 3.12 or 3.13. Results are conceptual estimates.

## Saved files

| File | Versions read | Version written or produced | Change rule |
|---|---|---|---|
| Project | 1, 2 | Same version as the typed project being saved | Explicit, non-destructive 1-to-2 conversion; no automatic downgrade. |
| Validation report | 1, 2 | Matches the validated project | Strict versioned reader. |
| Analysis run | 1, 2 | Matches the analyzed project | Immutable result with checked source and result identities. |
| Scenario diff | 1, 2 | Matches its project | Each saved diff is checked for internal consistency. |
| Catalog | 1 | 1 | Exact manifest and content pin required for external records. |
| Optimization problem/result/study | 1 | 1 | A saved study pins its problem, inputs and linked runs. |
| Analysis export, reproducibility report, optimization export | 1 | 1 | Derived outputs do not change their source run or study. |

Version numbers identify document contracts, not measured accuracy. Unknown
future versions are rejected instead of guessed. Some older version 1 scenario
files omit an explicit `comparison_schema_version`; the reader treats that
legacy omission as v1. This is not a general fallback for malformed version
fields. Schema files are in [`schemas/`](../../schemas/) and are generated from
the package's contracts.

The conversion function `convert_project_v1_to_v2` copies version-one project
intent into a new object, disables optional advanced studies by default, and
adds a migration record containing source/target versions, migration ID and UTC
time. Saving either project writes the version of that object. Keep the original
file when converting; no automatic reverse conversion is offered.

## Python and CLI promises

The names exported from [`cryoopt/__init__.py`](../../src/cryoopt/__init__.py)
are the supported Python entry points for this alpha. The user guides cover
the common subset: [analysis and persistence](PYTHON_API_WORKFLOWS.md),
[CLI commands](CLI_WORKFLOWS.md), [advanced studies](STUDIES.md), and
[custom cables](CUSTOM_CABLES.md). Internal modules are not a compatibility
promise. Later versions may change the API, but
they must describe them in release notes and cannot silently reinterpret saved
files. There is no announced deprecation or automatic migration beyond the
explicit project 1-to-2 conversion.

The CLI commands are `validate`, `analyze`, `compare`, `export`, `optimize`, and
`export-optimization`. Inspect each saved result's calculation, applicability,
evidence and feasibility statuses. Use source data that cover the exact
temperatures, configuration and operating conditions; CryoOpt does not fill
missing manufacturer properties or extrapolate beyond a supplied domain.

Report suspected software security issues through the reporting channel
in [`SECURITY.md`](../../SECURITY.md). External scientific accuracy feedback is
welcome but is distinct from a software security report.
