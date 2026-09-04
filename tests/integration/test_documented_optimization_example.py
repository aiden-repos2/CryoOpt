"""Keep the published synthetic optimization walkthrough executable."""

import json
import subprocess
import sys
from pathlib import Path

from cryoopt import load_optimization_study, verify_optimization_export

ROOT = Path(__file__).resolve().parents[2]


def test_documented_count_workflow(tmp_path: Path) -> None:
    inputs = tmp_path / "inputs"
    study_path = tmp_path / "study"
    export_path = tmp_path / "export"
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "examples/optimization/build_count_example.py"),
            str(inputs),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "cryoopt",
            "optimize",
            str(inputs / "problem.json"),
            "--project",
            str(inputs / "project.json"),
            "--output",
            str(study_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    summary = json.loads(result.stdout)
    assert summary["evaluated_count"] == 4
    assert summary["feasible_count"] == 2
    assert summary["selected_candidate_id"] == "candidate-0002"

    study = load_optimization_study(study_path)
    assert [candidate.outcome for candidate in study.result.candidates] == [
        "infeasible",
        "feasible",
        "feasible",
        "infeasible",
    ]
    assert study.result.candidates[1].assignment[1].option_id == "b-two"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "cryoopt",
            "export-optimization",
            str(study_path),
            "--output",
            str(export_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    verify_optimization_export(export_path)
