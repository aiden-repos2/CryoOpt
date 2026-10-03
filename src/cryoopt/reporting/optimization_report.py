"""Compact experimental optimization report from sealed saved values."""

from collections import Counter
from collections.abc import Mapping
from dataclasses import replace

from cryoopt.contracts.optimization_problem import OptimizationProblem
from cryoopt.contracts.optimization_result import (
    OptimizationResult,
    runless_failure_count,
    validate_result_against_problem,
)
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.reporting.document import (
    OPTIMIZATION_SECTION_TITLES,
    ReportDocument,
    ReportError,
    ReportFigure,
    ReportPolicy,
    ReportSection,
    ReportSource,
)
from cryoopt.reporting.privacy import disclose_view
from cryoopt.reporting.source_tables import field_table, scalar_fields
from cryoopt.visualization.optimization_views import optimization_views
from cryoopt.visualization.view_types import ViewSpec

_DEFAULT_POLICY = ReportPolicy()


def compose_optimization_report(
    problem: OptimizationProblem,
    result: OptimizationResult,
    runs: Mapping[str, AnalysisRunV2] | tuple[AnalysisRunV2, ...],
    *,
    policy: ReportPolicy = _DEFAULT_POLICY,
) -> ReportDocument:
    """Summarize already verified saved choices and runs without calculation."""
    validate_result_against_problem(problem, result)
    run_map = (
        dict(runs) if isinstance(runs, Mapping) else {run.run_id: run for run in runs}
    )
    _verify_run_links(result, run_map)
    views = optimization_views(problem, result, run_map)
    selected = {
        *(result.pareto_candidate_ids),
        *((result.selected_candidate_id,) if result.selected_candidate_id else ()),
    }
    solution = disclose_view(views[1], policy)
    links = disclose_view(_selected_rows(views[2], selected), policy)
    basis = (
        disclose_view(_selected_rows(views[3], selected), policy)
        if len(views) > 3
        else None
    )
    identity = _identity_table(problem, result)
    decisions = _decision_table(problem, result.problem_fingerprint)
    counts = Counter(candidate.outcome for candidate in result.candidates)
    outcome_summary = (
        ", ".join(f"{name}: {counts[name]}" for name in sorted(counts))
        or "no candidate rows (cancelled)"
    )
    runless_count = runless_failure_count(result)
    selection_withheld = result.completion_status == "complete_unverified"
    failure_note = (
        (
            f"{runless_count} choices have no linked forward run; their recorded "
            "failure reasons cannot be checked against a run. "
            + (
                "Selection was withheld because some choices were unverified."
                if selection_withheld
                else "Any selected design is best only among successfully "
                "evaluated choices."
            ),
        )
        if runless_count
        else ()
    )
    sections = (
        ReportSection(
            "1",
            OPTIMIZATION_SECTION_TITLES[0],
            tables=(identity,),
            notes=(
                f"{result.evaluated_count} of {result.combination_count} declared "
                f"choices evaluated; {result.completion_status}.",
                f"Candidate outcomes: {outcome_summary}.",
                *failure_note,
            ),
        ),
        ReportSection(
            "2",
            OPTIMIZATION_SECTION_TITLES[1],
            tables=(disclose_view(decisions, policy),),
            notes=(
                "The complete finite option records and required-case definitions "
                "remain in the pinned problem JSON.",
            ),
        ),
        ReportSection(
            "3",
            OPTIMIZATION_SECTION_TITLES[2],
            tables=(solution,),
            figures=(
                (ReportFigure("optimization-pareto", solution),)
                if policy.include_figures
                and len(problem.objectives) > 1
                and not selection_withheld
                else ()
            ),
            notes=(
                "Selection was withheld because some choices could not be "
                "verified against a forward run. No winner or Pareto front is "
                "asserted; inspect the candidate CSV for failure details."
                if selection_withheld
                else "No eligible design was selected. Check the candidate CSV for "
                "individual blocking reasons."
                if not selected and result.completion_status == "complete"
                else "Only fully feasible, comparable candidates can be selected.",
            ),
        ),
        ReportSection(
            "4",
            OPTIMIZATION_SECTION_TITLES[3],
            tables=(links, *((basis,) if basis is not None else ())),
            notes=(
                "Experimental conceptual engineering estimates, not certified "
                "performance or a validated hardware recommendation.",
                (
                    "No best design was ranked because selection was withheld. "
                    "No redesigned equilibrium temperature or unsupplied cost "
                    "is inferred."
                    if selection_withheld
                    else "The ranking is best only among successfully evaluated, "
                    "supplied choices. No redesigned equilibrium temperature or "
                    "unsupplied cost is inferred."
                ),
                (
                    "Run-backed numeric values retain their source checksum "
                    "and JSON path; inspect linked runs for model applicability. "
                    "Choices without a run retain their failure diagnostics."
                    if selection_withheld
                    else "Each displayed value retains its source checksum and "
                    "JSON path; inspect the linked run for model applicability and "
                    "input assumptions."
                ),
            ),
        ),
    )
    sources = (
        ReportSource(
            result.problem_fingerprint,
            "optimization_problem",
            result.problem_fingerprint,
        ),
        ReportSource(result.checksum, "optimization_result", result.result_fingerprint),
        *(
            ReportSource(run.checksum, "analysis_run", run.result_fingerprint)
            for run in sorted(run_map.values(), key=lambda item: item.run_id)
        ),
    )
    return ReportDocument(sources, sections, policy, report_schema_version=2)


def _verify_run_links(
    result: OptimizationResult, runs: Mapping[str, AnalysisRunV2]
) -> None:
    references = {
        reference.run_id: reference
        for candidate in result.candidates
        for reference in candidate.case_runs
    }
    if set(runs) != set(references):
        raise ReportError("REPORT_SOURCE_MISMATCH", "saved run set differs from result")
    for run_id, run in runs.items():
        reference = references[run_id]
        if (
            run.run_id != run_id
            or run.checksum != reference.run_artifact_hash
            or run.result_fingerprint != reference.run_result_fingerprint
            or run.input.scenario_id != reference.scenario_id
        ):
            raise ReportError("REPORT_SOURCE_MISMATCH", "saved run reference differs")


def _identity_table(
    problem: OptimizationProblem, result: OptimizationResult
) -> ViewSpec:
    payload = result.model_dump(mode="json", exclude_none=False)
    paths = (
        "/result_id",
        "/problem_fingerprint",
        "/algorithm_id",
        "/algorithm_version",
        "/completion_status",
        "/combination_count",
        "/evaluated_count",
        "/result_fingerprint",
        "/artifact_hash",
    )
    fields = ((path, payload[path[1:]]) for path in paths)
    table = field_table(
        "optimization-report-identity",
        "Saved study identity",
        result.checksum,
        fields,
        fingerprint=result.result_fingerprint,
    )
    return replace(
        table,
        notices=(f"Problem {problem.problem_id}; mode {problem.mode}.",),
    )


def _decision_table(problem: OptimizationProblem, fingerprint: str) -> ViewSpec:
    payload = problem.model_dump(mode="json", exclude_none=False)
    fields: list[tuple[str, str | int | float | bool | None]] = []
    for key in ("problem_id", "mode", "candidate_cap", "intended_use"):
        fields.extend(scalar_fields(payload[key], f"/{key}"))
    for key in ("required_cases", "objectives", "constraints"):
        fields.extend(scalar_fields(payload[key], f"/{key}"))
    if problem.mode == "generated_cable":
        domain = payload["generated_cable"]
        assert isinstance(domain, dict)
        fields.extend(
            scalar_fields(domain["assembly_id"], "/generated_cable/assembly_id")
        )
        for key in ("construction_options", "count_options"):
            options = domain[key]
            assert isinstance(options, list)
            for index, option in enumerate(options[:20]):
                fields.extend(
                    scalar_fields(
                        option["option_id"], f"/generated_cable/{key}/{index}/option_id"
                    )
                )
    else:
        for index, option in enumerate(problem.authored_designs[:20]):
            base = f"/authored_designs/{index}"
            fields.extend(
                (
                    (f"{base}/option_id", option.option_id),
                    (f"{base}/project/project_id", option.project.project_id),
                    (
                        f"{base}/project/project_fingerprint",
                        option.project.project_fingerprint,
                    ),
                )
            )
    return field_table(
        "optimization-report-decisions",
        "Declared decisions and limits",
        fingerprint,
        fields,
        fingerprint=fingerprint,
    )


def _selected_rows(view: ViewSpec, selected: set[str]) -> ViewSpec:
    return replace(
        view,
        rows=tuple(row for row in view.rows if row.row_id.split(":", 1)[0] in selected),
    )


__all__ = ["compose_optimization_report"]
