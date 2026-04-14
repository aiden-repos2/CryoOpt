import json
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

import pytest

ROOT = Path(__file__).parents[2]
PROJECT = ROOT / "examples/golden/gld_002/project.json"
EXPECTED_DELTAS = {
    "stage-100mk": -0.0000117,
    "stage-4k": -0.0001263,
    "stage-50k": -0.000612,
}


def test_compare_cli_exposes_the_published_gld_002_trade() -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "cryoopt",
            "compare",
            str(PROJECT),
            "--baseline",
            "ideal-intercepts",
            "--compact",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    payload = cast(dict[str, Any], json.loads(result.stdout))

    assert result.returncode == 6
    assert result.stderr == ""
    assert payload["comparison_status"] == "incomplete"
    assert payload["baseline_scenario_id"] == "ideal-intercepts"
    assert [item["scenario_id"] for item in payload["scenario_outcomes"]] == [
        "ideal-intercepts",
        "single-cable",
    ]
    rows = cast(list[dict[str, Any]], payload["metrics"])
    for stage_id, expected_delta in EXPECTED_DELTAS.items():
        row = next(
            item
            for item in rows
            if item.get("stage_id") == stage_id
            and item["metric_id"] == "capacity_required"
        )
        candidate = row["cells"][1]
        assert candidate["absolute_delta"] == pytest.approx(expected_delta)
        assert candidate["relative_delta"] == pytest.approx(-0.5)
