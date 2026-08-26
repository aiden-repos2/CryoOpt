# System-specific studies

CryoOpt's version 2 projects add optional studies to the existing thermal-budget
workflow. They use the refrigerator, operating case, measurements, and assumptions
you enter. None of the optional studies is required to run a thermal budget.

Start with a version 1 project if you already have one. In the desktop app, use
**File → Convert v1 project to v2...** to create a separate copy. In Python,
`convert_project_v1_to_v2(project)` returns the converted project; save it with
`write_system_project`. Conversion adds no study automatically and leaves the
original file unchanged.

Add study requests under a version 2 scenario's `study` field. The guided
builder groups the requests and response datasets. Validate the project before
analysis; the published version 2 JSON schema lists every field and unit.

| Request | Supply | Inspect in the saved run |
|---|---|---|
| `device` | Qubit/readout frequency, a measured temperature or explicit stage-to-device map, and optional limits | Equilibrium population or occupation, device temperature, limit and pass/fail |
| `fit` | Measurements for one installation/configuration/state, load zero, calibration/holdout roles, candidate families, optional criterion chosen before evaluation | Fitted coefficients, point residuals, held-out errors, criterion status and declared domain |
| `circulation` | MXC temperature stage, inlet temperature, heat source and basis, model, sweep domain, optional reference and available flow | Required flow and optional reference crossing/flow-limit check |
| `envelope` | A temperature sweep and named hard constraints for one stage | Feasible or empty interval, binding limits and unavailable checks |
| `cost` | Currency/year, horizon, itemized capital and annual costs, and sourced equipment power for electricity | Supplied totals and missing categories |

`study_results` is part of the sealed analysis run. The Python API returns
`AnalysisRunV2` for version 2 input; the CLI and desktop app use the same result.
Export includes `study_results.csv`, where absent values are blank and marked
`missing`, not zero. Reports and views are projections of saved values rather
than fresh calculations.

For circulation, `study_domain` is only the range to examine. It does not prove
the model is valid there. Supply a separately sourced
`model_applicability_domain` to make a bounded applicability claim; otherwise
the result is marked `screening_only`. Set `reference_flow` to find where
the calculated flow reaches that value. This does not establish pump capacity. Enter `available_flow_limit` separately if a
pass/fail flow check is needed. Required circulation is not purchased helium or
electrical input power.

For costs, a category counts as known only when supplied, including an explicit
zero-value line item. CryoOpt does not infer equipment power from circulation.
Without all categories, it shows known subtotals but no ownership total.

An `operating_case` records the workload, required stages, channels, and study
checks for a named nominal or adverse case. To verify a channel count, name the
corresponding cable assembly IDs; without that mapping the channel check is
unknown. A cable assembly can count toward only one channel kind; shared or
multiplexed wiring needs a separate explicit capacity model. Compare cases with
the same workload and requirements. Different
capability is labeled, not described as an efficiency gain. These are checks of
the supplied cases, not a probability or a guarantee about unexamined cases.

These results are conceptual engineering estimates. A fit passing its declared
held-out criterion supports only that specific check; it does not validate a
whole refrigerator. Device equilibrium calculations do not estimate coherence,
and the current thermal model does not solve new equilibrium stage temperatures
after a design change. The deferred interval-map research extension is not a
required study feature.
