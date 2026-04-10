import json
from copy import deepcopy
from pathlib import Path
from typing import Any, cast

import pytest

from cryoopt.io.catalog_json import (
    CATALOG_HASH_POLICY,
    MAX_CATALOG_BYTES,
    CatalogJsonError,
    canonical_catalog_json,
    catalog_content_hash,
    load_catalog_file,
    load_catalog_json,
    read_catalog_bytes,
)

ROOT = Path(__file__).parents[3]
CATALOG = ROOT / "examples/golden/gld_009/catalog.json"
CATALOG_HASH = "sha256:26507617a76557bace0a619ec486c5395d56f07981233ac04c75595ba15aae2c"


def _document() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(CATALOG.read_bytes()))


def test_valid_catalog_is_parsed_and_hash_is_reproducible() -> None:
    document = load_catalog_json(CATALOG.read_bytes())

    assert CATALOG_HASH_POLICY == "sha256-json-catalog-v1"
    assert catalog_content_hash(document) == CATALOG_HASH


def test_typed_catalog_round_trip_is_canonical() -> None:
    catalog = load_catalog_file(CATALOG.read_bytes())

    serialized = canonical_catalog_json(catalog)

    assert load_catalog_file(serialized) == catalog
    assert canonical_catalog_json(load_catalog_file(serialized)) == serialized
    assert tuple(item.record.record_id for item in catalog.records) == tuple(
        sorted(item.record.record_id for item in catalog.records)
    )


@pytest.mark.parametrize(
    "source",
    [
        b'{"manifest": {}, "records": [], "records": []}',
        b'{"value": NaN}',
        b'{"value": 1e309}',
        b"[]",
        b"\xff",
    ],
)
def test_catalog_parser_rejects_unsafe_json(source: bytes) -> None:
    with pytest.raises(CatalogJsonError) as raised:
        load_catalog_json(source)

    assert raised.value.code == "CATALOG_JSON_INVALID"


def test_hash_omits_only_the_manifest_content_hash() -> None:
    original = _document()
    changed_hash = deepcopy(original)
    manifest = cast(dict[str, Any], changed_hash["manifest"])
    manifest["content_hash"] = "sha256:" + "0" * 64
    changed_record = deepcopy(original)
    records = cast(list[dict[str, Any]], changed_record["records"])
    records[0]["review_decision"] = "pending"
    nested_hash = deepcopy(original)
    nested_records = cast(list[dict[str, Any]], nested_hash["records"])
    nested_record = cast(dict[str, Any], nested_records[0]["record"])
    nested_record["content_hash"] = "sha256:" + "0" * 64

    assert catalog_content_hash(changed_hash) == catalog_content_hash(original)
    assert catalog_content_hash(changed_record) != catalog_content_hash(original)
    assert catalog_content_hash(nested_hash) != catalog_content_hash(original)


def test_hash_normalizes_unicode_object_order_and_negative_zero() -> None:
    first: dict[str, Any] = {
        "manifest": {"content_hash": "ignored", "label": "Caf\u00e9"},
        "records": [{"z": -0.0, "a": "\u00e9"}],
    }
    second: dict[str, Any] = {
        "records": [{"a": "e\u0301", "z": 0.0}],
        "manifest": {"label": "Cafe\u0301", "content_hash": "changed"},
    }
    changed = deepcopy(second)
    changed_records = cast(list[dict[str, Any]], changed["records"])
    changed_records[0]["z"] = 5e-324

    assert catalog_content_hash(first) == catalog_content_hash(second)
    assert catalog_content_hash(changed) != catalog_content_hash(second)


def test_catalog_record_order_does_not_change_identity() -> None:
    original = _document()
    reordered = deepcopy(original)
    records = cast(list[dict[str, Any]], reordered["records"])
    records.reverse()

    catalog = load_catalog_file(json.dumps(reordered).encode())

    assert catalog_content_hash(reordered) == catalog_content_hash(original)
    assert [item.record.record_id for item in catalog.records] == sorted(
        item["record"]["record_id"] for item in records
    )


def test_typed_catalog_rejects_a_false_manifest_hash() -> None:
    document = _document()
    manifest = cast(dict[str, Any], document["manifest"])
    manifest["content_hash"] = "sha256:" + "0" * 64

    with pytest.raises(CatalogJsonError) as raised:
        load_catalog_file(json.dumps(document).encode())

    assert raised.value.code == "CATALOG_HASH_MISMATCH"


def test_catalog_file_reader_is_bounded(tmp_path: Path) -> None:
    catalog_path = tmp_path / "oversized.json"
    catalog_path.write_bytes(b" " * (MAX_CATALOG_BYTES + 1))

    with pytest.raises(CatalogJsonError) as raised:
        read_catalog_bytes(catalog_path)

    assert raised.value.code == "CATALOG_FILE_TOO_LARGE"
