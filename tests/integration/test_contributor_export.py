import csv
import io
import json
from pathlib import Path
from typing import Any, cast

import pytest

from cryoopt import (
    AnalysisRun,
    StageContributorBreakdown,
    StageContributorRow,
    analysis_run_json,
    analyze_project_bytes,
    analyze_project_file,
    export_result_file,
    load_analysis_run,
    rank_stage_contributors,
    run_csv_files,
    verify_export_bundle,
    write_analysis_run,
)
from cryoopt.application.contributor_export import stage_contributors_csv

ROOT = Path(__file__).resolve().parents[2]


def _rows(data: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(data.decode("utf-8"))))


def test_saved_cable_run_exports_exact_stage_rankings(tmp_path: Path) -> None:
    outcome = analyze_project_file(
        ROOT / "examples/golden/gld_002/project.json",
        scenario_id="ideal-intercepts",
    )
    assert isinstance(outcome, AnalysisRun)
    source = tmp_path / "run.json"
    write_analysis_run(source, outcome)
    restored = load_analysis_run(source.read_bytes())
    original = analysis_run_json(restored)
    table = stage_contributors_csv(restored)
    breakdowns = rank_stage_contributors(restored)

    rows = _rows(table.data)
    expected = [
        (breakdown.stage.stage_id, row)
        for breakdown in breakdowns
        for row in breakdown.rows
    ]
    assert all(isinstance(item, StageContributorBreakdown) for item in breakdowns)
    assert len(rows) == len(expected)
    for exported, (stage_id, row) in zip(rows, expected, strict=True):
        assert isinstance(row, StageContributorRow)
        assert exported["stage_id"] == stage_id
        assert exported["contribution_id"] == row.contribution.contribution_id
        assert exported["direction"] == row.direction
        assert exported["signed_heat_w"] == repr(row.signed_heat_w)
        assert exported["incoming_rank"] == (
            str(row.incoming_rank) if row.incoming_rank is not None else ""
        )
        assert exported["required_contributions_complete"] == "true"
        assert exported["result_fingerprint"] == restored.result_fingerprint

    at_4k = [row for row in rows if row["stage_id"] == "stage-4k"]
    assert [row["direction"] for row in at_4k] == ["incoming", "outgoing"]
    assert len({row["contribution_id"] for row in at_4k}) == 2
    assert len({row["owner_id"] for row in at_4k}) == 1
    assert [row["incoming_rank"] for row in at_4k] == ["1", ""]
    assert rank_stage_contributors(restored, "stage-4k") == (
        next(item for item in breakdowns if item.stage.stage_id == "stage-4k"),
    )

    destination = tmp_path / "bundle"
    manifest = export_result_file(source, destination)
    assert (destination / table.name).read_bytes() == table.data
    assert verify_export_bundle(destination) == manifest
    assert analysis_run_json(restored) == original == source.read_bytes()


@pytest.mark.parametrize("missing_support", [False, True])
def test_export_distinguishes_zero_and_unavailable_heat(
    reference_bytes: bytes, missing_support: bool
) -> None:
    document = cast(dict[str, Any], json.loads(reference_bytes))
    system = document["scenarios"][0]["system"]
    system["heat_sources"][0]["power"]["value"] = 0.0
    if missing_support:
        # Valid finite inputs can still exceed the heat calculation's float range.
        system["thermal_paths"][0]["area"]["value"] = 1e308
    outcome = analyze_project_bytes(json.dumps(document).encode())
    assert isinstance(outcome, AnalysisRun)
    restored = load_analysis_run(analysis_run_json(outcome))

    rows = _rows(stage_contributors_csv(restored).data)
    zero = next(row for row in rows if row["owner_id"] == "payload-fixed-1")
    support = next(row for row in rows if row["owner_id"] == "support-1")
    assert zero["direction"] == "zero"
    assert zero["signed_heat_w"] == "0.0"
    assert zero["incoming_rank"] == ""
    assert all(
        row["required_contributions_complete"] == str(not missing_support).lower()
        for row in rows
    )
    if missing_support:
        assert support["direction"] == "unavailable"
        assert support["signed_heat_w"] == support["incoming_rank"] == ""
        assert support["status"] != "valid"
        assert support["diagnostic_codes"]
        assert support["known_heat_in_subtotal_w"] == "0.0"
    else:
        assert support["direction"] == "incoming"
        assert support["incoming_rank"] == "1"


def test_empty_stage_keeps_summary_without_inventing_a_contributor(
    reference_bytes: bytes,
) -> None:
    document = cast(dict[str, Any], json.loads(reference_bytes))
    document["scenarios"][0]["system"]["nodes"].append(
        {
            "node_id": "stage-empty",
            "name": "Stage without loads or capacity",
            "role": "refrigerated_stage",
            "temperature": {"value": 50.0, "unit": "K"},
        }
    )
    outcome = analyze_project_bytes(json.dumps(document).encode())
    assert isinstance(outcome, AnalysisRun)
    (empty,) = rank_stage_contributors(outcome, "stage-empty")

    assert empty.rows == ()
    assert empty.required_contributions_complete
    assert empty.stage.capacity_w is None
    assert all(
        row["stage_id"] != "stage-empty"
        for row in _rows(stage_contributors_csv(outcome).data)
    )
    tables = {item.name: item.data for item in run_csv_files(outcome)}
    assert any(row["stage_id"] == "stage-empty" for row in _rows(tables["stages.csv"]))


@pytest.mark.parametrize("stage_id", ["missing", "ambient"])
def test_public_ranking_rejects_unknown_or_boundary_stages(
    reference_bytes: bytes, stage_id: str
) -> None:
    outcome = analyze_project_bytes(reference_bytes)
    assert isinstance(outcome, AnalysisRun)

    with pytest.raises(ValueError, match="unknown refrigerated stage"):
        rank_stage_contributors(outcome, stage_id)
