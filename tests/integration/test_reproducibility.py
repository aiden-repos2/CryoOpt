from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.application.compare_project import compare_project_bytes
from cryoopt.application.diff_context import DiffContext
from cryoopt.application.run_context import RunContext
from cryoopt.contracts.diff import ScenarioDiff
from cryoopt.contracts.run import AnalysisRun, RunEnvironment
from cryoopt.io.diff_json import (
    load_scenario_diff,
    scenario_diff_json,
)
from cryoopt.io.run_json import analysis_run_json, load_analysis_run
from cryoopt.visualization import render_run_figures

ROOT = Path(__file__).parents[2]
DIFF_PROJECT = ROOT / "examples/golden/gld_010/project.json"
PAIR = ("total-a-reference", "total-b-payload-plus")


def _environment(label: str) -> RunEnvironment:
    return RunEnvironment(
        python_version="3.12.0",
        platform=f"test-{label}",
        dependencies=("pint==0.24", "pydantic==2.10", "scipy==1.15"),
        locale="en_US" if label == "a" else "en_GB",
    )


def _run_context(label: str, *, scenario_id: str = "baseline") -> RunContext:
    offset = timedelta(seconds=0 if label == "a" else 1)
    return RunContext(
        run_id=f"run-{scenario_id}-{label}",
        created_at_utc=datetime(2026, 8, 4, 12, tzinfo=UTC) + offset,
        environment=_environment(label),
        build_id=f"build-{label}",
    )


def _diff_context(label: str, *, build_label: str | None = None) -> DiffContext:
    offset = timedelta(seconds=0 if label == "a" else 1)
    return DiffContext(
        diff_id=f"diff-{label}",
        created_at_utc=datetime(2026, 8, 4, 13, tzinfo=UTC) + offset,
        environment=_environment(label),
        build_id=f"build-{build_label or label}",
    )


def _run(value: object) -> AnalysisRun:
    assert isinstance(value, AnalysisRun)
    return value


def _diff(value: object) -> ScenarioDiff:
    assert isinstance(value, ScenarioDiff)
    return value


def test_run_scientific_identities_ignore_execution_metadata(
    reference_bytes: bytes,
) -> None:
    first = _run(analyze_project_bytes(reference_bytes, context=_run_context("a")))
    second = _run(analyze_project_bytes(reference_bytes, context=_run_context("b")))

    assert first.run_id != second.run_id
    assert first.created_at_utc != second.created_at_utc
    assert first.environment != second.environment
    assert first.input.project_fingerprint == second.input.project_fingerprint
    assert first.input.input_fingerprint == second.input.input_fingerprint
    assert first.result_fingerprint == second.result_fingerprint
    assert first.checksum != second.checksum

    restored = load_analysis_run(analysis_run_json(first, indent=None))
    assert restored == first
    assert restored.input.project_fingerprint == first.input.project_fingerprint
    assert restored.input.input_fingerprint == first.input.input_fingerprint
    assert restored.result_fingerprint == first.result_fingerprint
    assert restored.checksum == first.checksum


def test_diff_identity_tracks_basis_not_instance_context() -> None:
    source = DIFF_PROJECT.read_bytes()
    first = _diff(
        compare_project_bytes(
            source,
            baseline_scenario_id=PAIR[0],
            scenario_ids=PAIR,
            context=_diff_context("a"),
            run_contexts={item: _run_context("a", scenario_id=item) for item in PAIR},
        )
    )
    second = _diff(
        compare_project_bytes(
            source,
            baseline_scenario_id=PAIR[0],
            scenario_ids=PAIR,
            context=_diff_context("b", build_label="a"),
            run_contexts={item: _run_context("a", scenario_id=item) for item in PAIR},
        )
    )
    changed_basis = _diff(
        compare_project_bytes(
            source,
            baseline_scenario_id=PAIR[0],
            scenario_ids=PAIR,
            context=_diff_context("b"),
            run_contexts={item: _run_context("b", scenario_id=item) for item in PAIR},
        )
    )

    assert first.diff_id != second.diff_id
    assert first.environment != second.environment
    assert first.project_fingerprint == second.project_fingerprint
    assert first.diff_fingerprint == second.diff_fingerprint
    assert first.checksum != second.checksum
    assert tuple(item.checksum for item in first.scenario_outcomes) == tuple(
        item.checksum for item in second.scenario_outcomes
    )
    assert first.diff_fingerprint != changed_basis.diff_fingerprint
    assert tuple(item.basis for item in first.scenario_outcomes) != tuple(
        item.basis for item in changed_basis.scenario_outcomes
    )

    restored = load_scenario_diff(scenario_diff_json(first, indent=None))
    assert restored == first
    assert restored.diff_fingerprint == first.diff_fingerprint
    assert restored.checksum == first.checksum


def test_same_sealed_run_has_deterministic_svg_bytes(
    reference_bytes: bytes,
) -> None:
    run = _run(analyze_project_bytes(reference_bytes, context=_run_context("a")))
    restored = load_analysis_run(analysis_run_json(run, indent=None))

    first = render_run_figures(run, ("svg",))
    repeated = render_run_figures(run, ("svg",))
    reloaded = render_run_figures(restored, ("svg",))

    assert first == repeated == reloaded
    assert all(item.media_type == "image/svg+xml" for item in first)
    assert all(b"<svg" in item.data[:1000] for item in first)
