"""Generate committed JSON Schemas from the authoritative contracts."""

import json
from pathlib import Path

from cryoopt.contracts.schema_registry import SCHEMA_CONTRACTS

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    for relative_path, contract in SCHEMA_CONTRACTS:
        path = ROOT / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        schema = contract.model_json_schema(mode="validation")
        path.write_text(
            json.dumps(schema, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )


if __name__ == "__main__":
    main()
