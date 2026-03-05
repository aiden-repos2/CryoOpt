"""Generate committed JSON Schemas from the authoritative contracts."""

import json
from pathlib import Path

from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.validation import ValidationReport

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = {
    ROOT / "schemas/project/v1.schema.json": SystemProject,
    ROOT / "schemas/run/v1.schema.json": AnalysisRun,
    ROOT / "schemas/validation/v1.schema.json": ValidationReport,
}


def main() -> None:
    for path, contract in SCHEMAS.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        schema = contract.model_json_schema(mode="validation")
        path.write_text(
            json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    main()
