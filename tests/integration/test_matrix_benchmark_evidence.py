import json
import shutil
from dataclasses import replace
from math import inf, nextafter
from pathlib import Path

import pytest
from tests.matrix_evidence_support import run_tool, write_cell

from cryoopt.analysis.balances import evaluate_balances
from cryoopt.analysis.thermal_budget import evaluate_components
from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.contracts.run import AnalysisRun
from cryoopt.io.reproducibility_json import load_reproducibility_report
from cryoopt.io.run_integrity import seal_analysis_run
from cryoopt.io.run_json import load_analysis_run, write_analysis_run
from cryoopt.normalization.inputs import normalize_project_inputs

CELLS = ("ubuntu-24.04-py3.12", "ubuntu-24.04-py3.13")


@pytest.fixture
def evidence(tmp_path: Path) -> Path:
    root = tmp_path / "evidence"
    for cell in CELLS:
        write_cell(
            root,
            cell,
            python_version=f"{cell.rpartition('-py')[2]}.9",
            platform_name="Linux-test-x86_64",
            machine="x86_64",
            os_release={"id": "ubuntu", "version_id": "24.04"},
        )
    return root


@pytest.mark.parametrize("outside_tolerance", (False, True))
def test_benchmark_outputs_use_numerical_evidence_not_exact_cross_platform_hashes(
    evidence: Path, tmp_path: Path, outside_tolerance: bool
) -> None:
    _alter_benchmark_heat(evidence / CELLS[1], outside_tolerance)
    output, reports = tmp_path / "summary.json", tmp_path / "reports"
    outcome = run_tool(evidence, output, reports, CELLS)
    summary = json.loads(output.read_text(encoding="utf-8"))

    if outside_tolerance:
        assert outcome.returncode == 1
        assert "outside_tolerance" in summary["message"]
        return
    assert outcome.returncode == 0, outcome.stderr
    assert summary["reproducibility"][0]["status"] == "exact"
    diff = summary["benchmark_reproducibility"][0]
    assert diff["status"] == "within_tolerance"
    report = load_reproducibility_report((reports / diff["report"]).read_bytes())
    assert report.baseline.result_fingerprint != report.candidate.result_fingerprint
    assert report.baseline.scenario_fingerprint == report.candidate.scenario_fingerprint


def test_missing_or_mismatched_benchmark_proof_never_falls_back_to_hashes(
    evidence: Path, tmp_path: Path
) -> None:
    for case in ("missing", "legacy", "document", "input", "result", "project"):
        candidate = tmp_path / case
        shutil.copytree(evidence, candidate)
        directory = candidate / CELLS[1]
        report_path = directory / "benchmark.json"
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if case == "missing":
            (directory / "benchmark-run.json").unlink()
        elif case == "legacy":
            report["benchmark_schema_version"] = 1
            report.pop("run_checksum")
        elif case == "project":
            project = directory / "benchmark-project.json"
            project.write_bytes(project.read_bytes() + b" ")
        else:
            field = {
                "document": "run_checksum",
                "input": "scenario_fingerprint",
                "result": "result_fingerprint",
            }[case]
            report[field] = "sha256:" + "f" * 64
            if case == "result":
                report["result_fingerprints"] = [report[field]] * 5
        report_path.write_text(json.dumps(report), encoding="utf-8")
        output = tmp_path / f"{case}-summary.json"

        outcome = run_tool(candidate, output, tmp_path / f"{case}-reports", CELLS)

        assert outcome.returncode == 1, case
        assert json.loads(output.read_text(encoding="utf-8"))["status"] == "failed"


def test_sibling_source_distribution_report_is_not_a_wheel_matrix_cell(
    evidence: Path, tmp_path: Path
) -> None:
    directory = evidence / f"sdist-{CELLS[0]}"
    directory.mkdir()
    (directory / "sdist-smoke.json").write_text(
        json.dumps({"cell_id": None, "status": "passed"}), encoding="utf-8"
    )
    output = tmp_path / "summary.json"

    outcome = run_tool(evidence, output, tmp_path / "reports", CELLS)

    assert outcome.returncode == 0, outcome.stderr
    assert json.loads(output.read_text(encoding="utf-8"))["expected_cells"] == list(
        CELLS
    )


def test_consistent_wrong_geometry_cannot_claim_the_archived_source_hash(
    evidence: Path, tmp_path: Path
) -> None:
    for cell_id in CELLS:
        directory = evidence / cell_id
        run_path = directory / "benchmark-run.json"
        original = load_analysis_run(run_path.read_bytes())
        source = json.loads((directory / "benchmark-project.json").read_bytes())
        source["scenarios"][0]["system"]["thermal_paths"][0]["length"]["value"] *= 2
        outcome = analyze_project_bytes(json.dumps(source).encode())
        assert isinstance(outcome, AnalysisRun)
        spoofed_input = outcome.input.model_copy(
            update={
                "source_artifact_hash": original.input.source_checksum,
            }
        )
        spoofed = seal_analysis_run(
            outcome.model_copy(
                update={
                    "input": spoofed_input,
                    "environment": original.environment,
                }
            )
        )
        write_analysis_run(run_path, spoofed)
        assert load_analysis_run(run_path.read_bytes()) == spoofed
        report_path = directory / "benchmark.json"
        report = json.loads(report_path.read_bytes())
        report.update(
            project_fingerprint=spoofed.input.project_fingerprint,
            scenario_fingerprint=spoofed.input.input_fingerprint,
            result_fingerprint=spoofed.result_fingerprint,
            result_fingerprints=[spoofed.result_fingerprint] * 5,
            run_checksum=spoofed.checksum,
        )
        report_path.write_text(json.dumps(report), encoding="utf-8")
    output = tmp_path / "summary.json"

    result = run_tool(evidence, output, tmp_path / "reports", CELLS)

    assert result.returncode == 1
    summary = json.loads(output.read_bytes())
    assert "benchmark source project differs from archived input" in summary["message"]


def _alter_benchmark_heat(directory: Path, outside_tolerance: bool) -> None:
    run_path = directory / "benchmark-run.json"
    run = load_analysis_run(run_path.read_bytes())
    original = run.contributions[0]
    assert original.heat_current_w is not None
    heat = 1e-5 if outside_tolerance else nextafter(original.heat_current_w, inf)
    changed = original.model_copy(
        update={
            "heat_current_w": heat,
            "ledger_entries": tuple(
                entry.model_copy(
                    update={
                        "signed_heat_w": -heat if entry.signed_heat_w < 0 else heat,
                    }
                )
                for entry in original.ledger_entries
            ),
        }
    )
    contributions = (changed, *run.contributions[1:])
    scenario = normalize_project_inputs(run.input.source_project_snapshot).scenarios[0]
    components = replace(evaluate_components(scenario), contributions=contributions)
    balances = evaluate_balances(scenario, components)
    changed_run = seal_analysis_run(
        run.model_copy(
            update={
                "contributions": contributions,
                "stage_balances": balances.stage_balances,
                "system_balance": balances.system_balance,
            }
        )
    )
    write_analysis_run(run_path, changed_run)
    report_path = directory / "benchmark.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report.update(
        result_fingerprint=changed_run.result_fingerprint,
        result_fingerprints=[changed_run.result_fingerprint] * 5,
        run_checksum=changed_run.checksum,
    )
    report_path.write_text(json.dumps(report), encoding="utf-8")
