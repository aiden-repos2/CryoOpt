import json
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

ROOT = Path(__file__).parents[2]
BENCHMARK = ROOT / "tools/run_reference_benchmark.py"


def test_reference_benchmark_writes_environment_and_timing_evidence(
    tmp_path: Path,
) -> None:
    report = tmp_path / "evidence" / "benchmark.json"
    result = subprocess.run(
        [
            sys.executable,
            str(BENCHMARK),
            "--repetitions",
            "1",
            "--output",
            str(report),
        ],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )
    payload = cast(dict[str, Any], json.loads(result.stdout))

    assert result.returncode == 0
    assert result.stderr == ""
    assert json.loads(report.read_text(encoding="utf-8")) == payload
    assert payload["passed"] is True
    assert payload["stage_count"] == 10
    assert payload["load_path_count"] == 200
    assert payload["project_sha256"].startswith("sha256:")
    assert payload["project_fingerprint"].startswith("sha256:")
    assert payload["scenario_fingerprint"].startswith("sha256:")
    assert payload["result_fingerprints"] == [payload["result_fingerprint"]]
    environment = payload["environment"]
    assert environment["cryoopt_version"]
    dependency_names = {item.partition("==")[0] for item in environment["dependencies"]}
    assert dependency_names == {"numpy", "pint", "pydantic", "scipy"}
