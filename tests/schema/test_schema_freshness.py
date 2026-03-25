import json
from pathlib import Path

from pydantic import BaseModel
from tests.conftest import ROOT

from cryoopt.contracts.diff import ScenarioDiff
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.validation import ValidationReport


def test_committed_schemas_match_contracts() -> None:
    expected: dict[Path, type[BaseModel]] = {
        ROOT / "schemas/diff/v1.schema.json": ScenarioDiff,
        ROOT / "schemas/project/v1.schema.json": SystemProject,
        ROOT / "schemas/run/v1.schema.json": AnalysisRun,
        ROOT / "schemas/validation/v1.schema.json": ValidationReport,
    }
    for path, contract in expected.items():
        committed = json.loads(path.read_text(encoding="utf-8"))
        assert committed == contract.model_json_schema(mode="validation")
