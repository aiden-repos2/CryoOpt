from pathlib import Path
from time import perf_counter

from tools.generate_performance_fixture import performance_project_json

from cryoopt.application.analyze_project import analyze_project_file
from cryoopt.contracts.run import AnalysisRun

ROOT = Path(__file__).parents[2]
PROJECT = ROOT / "examples/performance/reference_10_stage_200_paths/project.json"


def test_performance_fixture_is_fresh() -> None:
    assert PROJECT.read_bytes() == performance_project_json()


def test_supported_size_calculation_completes_within_five_seconds() -> None:
    started = perf_counter()
    outcome = analyze_project_file(PROJECT, scenario_id="reference-200-paths")
    elapsed = perf_counter() - started

    assert isinstance(outcome, AnalysisRun)
    assert len(outcome.stage_balances) == 10
    assert len(outcome.contributions) == 200
    assert outcome.diagnostics == ()
    assert elapsed < 5.0
