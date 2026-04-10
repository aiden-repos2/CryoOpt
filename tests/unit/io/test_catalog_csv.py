import csv
import hashlib
import io
import json
from pathlib import Path
from typing import Any, cast

import pytest

from cryoopt.contracts.catalog_file import CatalogFile
from cryoopt.io import catalog_csv, catalog_csv_parsing
from cryoopt.io.catalog_csv import (
    CATALOG_CSV_COLUMNS,
    MAX_CATALOG_CSV_BYTES,
    MAX_CATALOG_CSV_ROWS,
    CatalogCsvError,
    catalog_csv_files,
    load_catalog_csv,
)
from cryoopt.io.catalog_json import load_catalog_file

ROOT = Path(__file__).parents[3]
CATALOG = ROOT / "examples/golden/gld_009/catalog.json"


def _bundle() -> tuple[bytes, bytes]:
    files = {item.name: item.data for item in catalog_csv_files(_catalog())}
    return files["catalog.metadata.json"], files["catalog.records.csv"]


def _catalog() -> CatalogFile:
    return load_catalog_file(CATALOG.read_bytes())


def _table(data: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(data.decode("utf-8"), newline="")))


def _csv(rows: list[list[str]]) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerows(rows)
    return stream.getvalue().encode()


def _metadata_for(
    metadata: bytes,
    records: bytes,
    *,
    row_count: int | None = None,
) -> bytes:
    document = cast(dict[str, Any], json.loads(metadata))
    document["records_file_hash"] = f"sha256:{hashlib.sha256(records).hexdigest()}"
    if row_count is not None:
        document["row_count"] = row_count
    return (json.dumps(document, sort_keys=True) + "\n").encode()


def test_catalog_csv_bundle_is_deterministic_and_round_trips() -> None:
    catalog = _catalog()
    first = catalog_csv_files(catalog)
    second = catalog_csv_files(catalog)
    metadata, records = _bundle()

    assert tuple(item.name for item in first) == (
        "catalog.metadata.json",
        "catalog.records.csv",
    )
    assert first == second
    assert tuple(_table(records)[0]) == CATALOG_CSV_COLUMNS
    assert json.loads(metadata)["exchange_schema_version"] == 1
    assert load_catalog_csv(metadata, records) == catalog


def test_csv_row_order_is_not_catalog_identity() -> None:
    metadata, records = _bundle()
    table = _table(records)
    reordered = _csv([table[0], *reversed(table[1:])])
    restored = load_catalog_csv(_metadata_for(metadata, reordered), reordered)

    assert restored == _catalog()
    assert catalog_csv_files(restored) == catalog_csv_files(_catalog())


@pytest.mark.parametrize(
    ("header", "code"),
    [
        (
            [*CATALOG_CSV_COLUMNS[:-1], "record_version"],
            "CATALOG_CSV_HEADER_DUPLICATE",
        ),
        (
            [*CATALOG_CSV_COLUMNS[:-1], "unknown"],
            "CATALOG_CSV_HEADER_UNKNOWN",
        ),
        (
            list(reversed(CATALOG_CSV_COLUMNS)),
            "CATALOG_CSV_HEADER_INVALID",
        ),
    ],
)
def test_headers_are_fixed_and_closed(header: list[str], code: str) -> None:
    metadata, records = _bundle()
    table = _table(records)
    changed = _csv([header, *table[1:]])

    with pytest.raises(CatalogCsvError) as raised:
        load_catalog_csv(_metadata_for(metadata, changed), changed)

    assert raised.value.code == code


@pytest.mark.parametrize(
    "payload",
    [
        "{",
        '{"value":NaN}',
        '{"record_id":"first","record_id":"second"}',
    ],
)
def test_record_payload_must_be_strict_typed_json(payload: str) -> None:
    metadata, records = _bundle()
    table = _table(records)
    table[1][4] = payload
    changed = _csv(table)

    with pytest.raises(CatalogCsvError) as raised:
        load_catalog_csv(_metadata_for(metadata, changed), changed)

    assert raised.value.code == "CATALOG_CSV_RECORD_INVALID"


def test_identity_columns_and_record_keys_must_be_consistent() -> None:
    metadata, records = _bundle()
    table = _table(records)
    mismatched = [row.copy() for row in table]
    mismatched[1][2] = "different-record-id"
    mismatch_data = _csv(mismatched)

    with pytest.raises(CatalogCsvError) as raised:
        load_catalog_csv(_metadata_for(metadata, mismatch_data), mismatch_data)
    assert raised.value.code == "CATALOG_CSV_IDENTITY_MISMATCH"

    duplicated_data = _csv([*table, table[1]])
    with pytest.raises(CatalogCsvError) as raised:
        load_catalog_csv(
            _metadata_for(metadata, duplicated_data, row_count=3),
            duplicated_data,
        )
    assert raised.value.code == "CATALOG_CSV_RECORD_DUPLICATE"


def test_records_file_count_and_catalog_hash_are_verified() -> None:
    metadata, records = _bundle()

    with pytest.raises(CatalogCsvError) as raised:
        load_catalog_csv(metadata, records + b"\n")
    assert raised.value.code == "CATALOG_CSV_RECORDS_HASH_MISMATCH"

    with pytest.raises(CatalogCsvError) as raised:
        load_catalog_csv(_metadata_for(metadata, records, row_count=1), records)
    assert raised.value.code == "CATALOG_CSV_ROW_COUNT_MISMATCH"

    document = cast(dict[str, Any], json.loads(metadata))
    manifest = cast(dict[str, Any], document["manifest"])
    manifest["content_hash"] = "sha256:" + "0" * 64
    false_manifest = json.dumps(document).encode()
    with pytest.raises(CatalogCsvError) as raised:
        load_catalog_csv(false_manifest, records)
    assert raised.value.code == "CATALOG_CSV_CATALOG_HASH_MISMATCH"


def test_metadata_rejects_duplicate_and_unknown_fields() -> None:
    metadata, records = _bundle()
    text = metadata.decode().rstrip()
    duplicate = (text[:-1] + ',"row_count":2}').encode()
    document = cast(dict[str, Any], json.loads(metadata))
    document["unknown"] = True
    missing_version = cast(dict[str, Any], json.loads(metadata))
    del missing_version["exchange_schema_version"]

    for invalid in (
        duplicate,
        json.dumps(document).encode(),
        json.dumps(missing_version).encode(),
    ):
        with pytest.raises(CatalogCsvError) as raised:
            load_catalog_csv(invalid, records)
        assert raised.value.code == "CATALOG_CSV_METADATA_INVALID"


def test_exchange_size_and_row_limits_are_explicit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert MAX_CATALOG_CSV_BYTES == 50 * 1024 * 1024
    assert MAX_CATALOG_CSV_ROWS == 250_000
    metadata, records = _bundle()

    monkeypatch.setattr(catalog_csv, "MAX_CATALOG_CSV_BYTES", 10)
    with pytest.raises(CatalogCsvError) as raised:
        load_catalog_csv(metadata, records)
    assert raised.value.code == "CATALOG_CSV_BUNDLE_TOO_LARGE"

    monkeypatch.setattr(catalog_csv, "MAX_CATALOG_CSV_BYTES", 50 * 1024 * 1024)
    monkeypatch.setattr(catalog_csv_parsing, "MAX_CATALOG_CSV_ROWS", 1)
    with pytest.raises(CatalogCsvError) as raised:
        load_catalog_csv(metadata, records)
    assert raised.value.code == "CATALOG_CSV_ROW_LIMIT"
