"""Regenerate committed JSON Schemas from their Pydantic contracts."""

import json
from pathlib import Path

from pydantic import BaseModel

from cryoopt.contracts.diff import ScenarioDiff
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.validation import ValidationReport

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS: tuple[tuple[str, type[BaseModel]], ...] = (
    ("schemas/diff/v1.schema.json", ScenarioDiff),
    ("schemas/project/v1.schema.json", SystemProject),
    ("schemas/run/v1.schema.json", AnalysisRun),
    ("schemas/validation/v1.schema.json", ValidationReport),
)


def main() -> None:
    for relative_path, contract in SCHEMAS:
        payload = contract.model_json_schema(mode="validation")
        text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
        (ROOT / relative_path).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
