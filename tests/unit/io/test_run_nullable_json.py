"""Calculation failures persist as nulls, never missing keys or fake zeroes."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from cryoopt import analyze_project_bytes
from cryoopt.contracts.run import AnalysisRun
from cryoopt.io.run_integrity import identities_match
from cryoopt.io.run_json import (
    RunJsonError,
    analysis_run_json,
    load_analysis_run,
    read_run_bytes,
    write_analysis_run,
)


def _run(reference: bytes, case: str) -> AnalysisRun:
    project = json.loads(reference)
    if case == "cable":
        path = Path(__file__).parents[3] / "examples/golden/gld_004/project.json"
        project = json.loads(path.read_bytes())
        construction = project["scenarios"][0]["system"]["cable_assemblies"][0][
            "construction"
        ]
        construction["constituents"][0]["cross_section"]["value"] = 1e308
    else:
        sources = project["scenarios"][0]["system"]["heat_sources"]
        sources[0]["power"]["value"] = 1e308
        second = deepcopy(sources[0])
        second["source_id"] = "overflow-second"
        sources.append(second)
    result = analyze_project_bytes(json.dumps(project).encode())
    assert isinstance(result, AnalysisRun)
    return result


@pytest.mark.parametrize("case", ("cable", "balance"))
@pytest.mark.parametrize("indent", (2, None))
def test_required_nullable_run_fields_round_trip(
    reference_bytes: bytes, tmp_path: Path, case: str, indent: int | None
) -> None:
    run = _run(reference_bytes, case)
    before = run.model_dump_json()
    if case == "cable":
        assert run.cable_results[0].trade is None
        assert run.cable_results[0].diagnostic_codes
    else:
        assert run.stage_balances[0].known_heat_in_subtotal_w is None
        assert run.stage_balances[0].known_heat_out_subtotal_w is None
        assert "BALANCE_NUMERIC_INVALID" in run.stage_balances[0].diagnostic_codes
    data = analysis_run_json(run, indent=indent)
    loaded = load_analysis_run(data)
    assert loaded == run
    assert identities_match(loaded)
    assert loaded.run_schema_version == 1
    assert run.model_dump_json() == before
    destination = tmp_path / "nested" / "run.json"
    write_analysis_run(destination, run)
    assert load_analysis_run(read_run_bytes(destination)) == run


def test_missing_required_run_null_remains_invalid(reference_bytes: bytes) -> None:
    run = _run(reference_bytes, "cable")
    payload = json.loads(analysis_run_json(run))
    del payload["cable_results"][0]["trade"]
    with pytest.raises(RunJsonError) as caught:
        load_analysis_run(json.dumps(payload).encode())
    assert caught.value.code == "RUN_SCHEMA_INVALID"
