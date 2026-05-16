from pathlib import Path

import pytest
from tools import run_reference_benchmark as benchmark

from cryoopt.application.analyze_project import analyze_project_file
from cryoopt.contracts.run import AnalysisRun


@pytest.mark.parametrize("persist_run", (False, True))
def test_saving_the_final_benchmark_run_is_outside_every_timed_region(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, persist_run: bool
) -> None:
    run = analyze_project_file(benchmark.DEFAULT_PROJECT)
    assert isinstance(run, AnalysisRun)
    events: list[str] = []
    times = iter((0.0, 0.2, 1.0, 1.25))

    def clock() -> float:
        events.append("clock")
        return next(times)

    def analyze(project: Path, *, scenario_id: str) -> AnalysisRun:
        events.append("analyze")
        return run

    def save(destination: Path, result: AnalysisRun) -> None:
        assert destination == tmp_path / "benchmark-run.json" and result is run
        events.append("save")

    monkeypatch.setattr(benchmark, "perf_counter", clock)
    monkeypatch.setattr(benchmark, "analyze_project_file", analyze)
    monkeypatch.setattr(benchmark, "write_analysis_run", save)
    report = benchmark.measure(
        benchmark.DEFAULT_PROJECT,
        1,
        5.0,
        run_file=tmp_path / "benchmark-run.json" if persist_run else None,
    )

    assert events == ["clock", "analyze", "clock"] * 2 + (
        ["save"] if persist_run else []
    )
    assert report["durations_s"] == [0.25]
    assert report["benchmark_schema_version"] == (2 if persist_run else 1)
    assert report.get("run_checksum") == (run.checksum if persist_run else None)


def test_repetitions_must_still_be_exact_before_any_document_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = analyze_project_file(benchmark.DEFAULT_PROJECT)
    assert isinstance(run, AnalysisRun)
    different = run.model_copy(update={"result_fingerprint": "sha256:" + "f" * 64})
    outcomes = iter((run, run, different))

    def analyze(project: Path, *, scenario_id: str) -> AnalysisRun:
        return next(outcomes)

    monkeypatch.setattr(benchmark, "analyze_project_file", analyze)
    destination = tmp_path / "benchmark-run.json"
    with pytest.raises(RuntimeError, match="repetitions changed result fingerprint"):
        benchmark.measure(benchmark.DEFAULT_PROJECT, 2, 5.0, run_file=destination)
    assert not destination.exists()


def test_existing_benchmark_run_is_never_replaced(tmp_path: Path) -> None:
    destination = tmp_path / "benchmark-run.json"
    destination.write_bytes(b"previous evidence")
    with pytest.raises(ValueError, match="file already exists"):
        benchmark.measure(benchmark.DEFAULT_PROJECT, 1, 5.0, run_file=destination)
    assert destination.read_bytes() == b"previous evidence"
