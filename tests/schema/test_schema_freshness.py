import json

from tests.conftest import ROOT

from cryoopt.contracts.schema_registry import SCHEMA_CONTRACTS


def test_committed_schemas_match_contracts() -> None:
    paths = tuple(path for path, _ in SCHEMA_CONTRACTS)
    assert paths == tuple(sorted(set(paths)))
    for relative_path, contract in SCHEMA_CONTRACTS:
        path = ROOT / relative_path
        committed = json.loads(path.read_text(encoding="utf-8"))
        assert committed == contract.model_json_schema(mode="validation")
