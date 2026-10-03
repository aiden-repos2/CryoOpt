"""A failed study publication leaves no destination or staging debris."""

from pathlib import Path

import pytest
from tests.integration._optimization_support import (
    cable_document,
    generated_problem,
    project,
    ref,
)

from cryoopt.application import optimization_bundle
from cryoopt.application.optimization_bundle import (
    load_optimization_study,
    save_optimization_study,
)
from cryoopt.application.optimization_workflow import (
    OptimizationStudy,
    run_optimization,
)


def _study() -> OptimizationStudy:
    source = project(cable_document())
    return run_optimization(
        generated_problem(source), {ref(source).project_fingerprint: source}
    )


def test_write_failure_removes_staging_and_keeps_destination_absent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destination = tmp_path / "study"
    sentinel = tmp_path / "keep.txt"
    sentinel.write_text("unchanged")
    original_write = Path.write_bytes

    def fail_result_write(path: Path, data: bytes) -> int:
        if path.name == "result.json" and path.parent.name.startswith(".study."):
            raise OSError("synthetic write failure")
        return original_write(path, data)

    monkeypatch.setattr(Path, "write_bytes", fail_result_write)
    with pytest.raises(OSError, match="synthetic write failure"):
        save_optimization_study(destination, _study())

    assert not destination.exists()
    assert sorted(item.name for item in tmp_path.iterdir()) == ["keep.txt"]
    assert sentinel.read_text() == "unchanged"


def test_publish_failure_removes_verified_staging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destination = tmp_path / "study"
    study = _study()
    observed: list[Path] = []

    def fail_publish(staging: Path, target: Path) -> None:
        assert target == destination
        assert load_optimization_study(staging).result == study.result
        observed.append(staging)
        raise OSError("synthetic publish failure")

    monkeypatch.setattr(optimization_bundle.os, "rename", fail_publish)
    with pytest.raises(OSError, match="synthetic publish failure"):
        save_optimization_study(destination, study)

    assert len(observed) == 1
    assert not observed[0].exists()
    assert not destination.exists()
    assert list(tmp_path.iterdir()) == []
