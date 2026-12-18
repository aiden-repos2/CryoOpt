import json
from pathlib import Path

import pytest
from tests.conftest import ROOT
from tools import generate_schemas

from cryoopt.contracts.schema_registry import SCHEMA_CONTRACTS


def test_committed_schemas_match_contracts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(generate_schemas, "ROOT", tmp_path)
    generate_schemas.main()
    paths = tuple(path for path, _ in SCHEMA_CONTRACTS)
    assert paths == tuple(sorted(set(paths)))
    for relative_path, contract in SCHEMA_CONTRACTS:
        path = ROOT / relative_path
        committed = json.loads(path.read_text(encoding="utf-8"))
        assert committed == contract.model_json_schema(mode="validation")
        assert (tmp_path / relative_path).read_bytes() == path.read_bytes()
