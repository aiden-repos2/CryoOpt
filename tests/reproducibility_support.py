"""Deterministic sealed runs and policies for reproducibility tests."""

from datetime import UTC, datetime
from pathlib import Path

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.application.reproduce_runs import (
    ReproducibilityContext,
    compare_run_objects,
)
from cryoopt.application.run_context import RunContext
from cryoopt.contracts.reproducibility import (
    ReproducibilityReport,
    ReproducibilityTolerancePolicy,
    ToleranceRule,
)
from cryoopt.contracts.run import AnalysisRun, RunEnvironment

PROJECT = Path(__file__).parents[1] / "examples/golden/gld_002/project.json"


def sealed_run(index: int) -> AnalysisRun:
    outcome = analyze_project_bytes(
        PROJECT.read_bytes(),
        scenario_id="ideal-intercepts",
        context=RunContext(
            run_id=f"reproducibility-run-{index}",
            created_at_utc=datetime(2026, 8, 4, 12, index, tzinfo=UTC),
            environment=RunEnvironment(
                python_version="3.12.0",
                platform=f"test-platform-{index}",
                dependencies=("pydantic==2.10", "scipy==1.15"),
                locale="C",
            ),
            build_id=f"test-build-{index}",
        ),
    )
    assert isinstance(outcome, AnalysisRun)
    return outcome


def tolerance_policy(
    *,
    power: tuple[float, float] = (1e-12, 1e-9),
    mass: tuple[float, float] = (1e-6, 1e-9),
    duration: tuple[float, float] = (1e-12, 1e-9),
    attenuation: tuple[float, float] = (1e-6, 1e-9),
    dimensionless: tuple[float, float] = (1e-12, 1e-9),
) -> ReproducibilityTolerancePolicy:
    def rule(values: tuple[float, float]) -> ToleranceRule:
        return ToleranceRule(absolute_tolerance=values[0], relative_tolerance=values[1])

    return ReproducibilityTolerancePolicy(
        policy_id="cross-platform-v1",
        policy_version=1,
        power=rule(power),
        mass=rule(mass),
        duration=rule(duration),
        attenuation=rule(attenuation),
        dimensionless=rule(dimensionless),
    )


def report_fixture() -> ReproducibilityReport:
    return compare_run_objects(
        sealed_run(0),
        sealed_run(1),
        tolerance_policy=tolerance_policy(),
        context=ReproducibilityContext(
            report_id="reproducibility-report-1",
            created_at_utc=datetime(2026, 8, 4, 14, tzinfo=UTC),
        ),
    )
