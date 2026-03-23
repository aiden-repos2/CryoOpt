import json
from copy import deepcopy
from pathlib import Path
from typing import Any, cast

import pytest
from pydantic import ValidationError

from cryoopt.contracts.catalog_file import CatalogFile

ROOT = Path(__file__).parents[2]
CATALOG = ROOT / "examples/golden/gld_009/catalog.json"


def _document() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(CATALOG.read_bytes()))


def test_catalog_file_uses_the_explicit_record_type_discriminator() -> None:
    catalog = CatalogFile.model_validate_json(CATALOG.read_bytes(), strict=True)

    assert tuple(entry.record_type for entry in catalog.records) == (
        "capacity",
        "capacity",
    )
    assert catalog.records[0].record.record_id == "gld-009-approved-capacity"


def test_catalog_file_rejects_record_type_payload_mismatch() -> None:
    document = _document()
    records = cast(list[dict[str, Any]], document["records"])
    records[0]["record_type"] = "material"

    with pytest.raises(ValidationError):
        CatalogFile.model_validate(document, strict=True)


def test_catalog_file_rejects_duplicate_record_keys_and_extra_fields() -> None:
    duplicate = _document()
    records = cast(list[dict[str, Any]], duplicate["records"])
    records.append(deepcopy(records[0]))
    with pytest.raises(ValidationError, match="must be unique"):
        CatalogFile.model_validate_json(json.dumps(duplicate), strict=True)

    extra = _document()
    extra["unexpected"] = True
    with pytest.raises(ValidationError, match="Extra inputs"):
        CatalogFile.model_validate_json(json.dumps(extra), strict=True)
