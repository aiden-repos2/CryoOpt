import json
from pathlib import Path

import pytest
from tests.unit._counted_fixture import project_document

from cryoopt.cli import app
from cryoopt.io.project_json import load_system_project, write_system_project
from cryoopt.io.run_json import load_analysis_run


@pytest.mark.parametrize("version", [1, 2])
def test_cli_analyzes_counted_heat_without_external_multiplication(
    tmp_path: Path,
    reference_bytes: bytes,
    capsys: pytest.CaptureFixture[str],
    version: int,
) -> None:
    project = load_system_project(
        json.dumps(project_document(reference_bytes, version=version)).encode()
    )
    project_path = tmp_path / "project.json"
    run_path = tmp_path / "run.json"
    write_system_project(project_path, project)
    assert app.main(["analyze", str(project_path), "--output", str(run_path)]) == 0
    assert json.loads(capsys.readouterr().out) == json.loads(run_path.read_bytes())
    run = load_analysis_run(run_path.read_bytes())
    measured = next(
        item for item in run.contributions if item.owner_id == "measured-wires"
    )
    assert measured.heat_current_w == pytest.approx(60e-6)
