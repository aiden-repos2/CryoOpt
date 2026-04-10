"""Version-one two-file catalog CSV exchange."""

import hashlib
import json
from pathlib import Path

from cryoopt.contracts.catalog_file import (
    MAX_CATALOG_CSV_ROWS,
    CatalogCsvMetadata,
    CatalogFile,
    CatalogFileEntry,
)
from cryoopt.io.catalog_csv_parsing import (
    CATALOG_CSV_COLUMNS,
    MAX_CATALOG_CSV_BYTES,
    CatalogCsvError,
    parse_catalog_metadata,
    parse_catalog_records,
)
from cryoopt.io.catalog_json import catalog_content_hash
from cryoopt.io.csv_encoding import CsvFile, encode_csv

CATALOG_CSV_METADATA_FILENAME = "catalog.metadata.json"
CATALOG_CSV_RECORDS_FILENAME = "catalog.records.csv"


def catalog_csv_files(catalog: CatalogFile) -> tuple[CsvFile, ...]:
    _verify_catalog_hash(catalog)
    records_data = _records_csv(catalog.records)
    metadata = CatalogCsvMetadata(
        manifest=catalog.manifest,
        row_count=len(catalog.records),
        records_file_hash=_digest(records_data),
    )
    files = (
        CsvFile(CATALOG_CSV_METADATA_FILENAME, catalog_csv_metadata_json(metadata)),
        CsvFile(CATALOG_CSV_RECORDS_FILENAME, records_data),
    )
    return tuple(sorted(files, key=lambda item: item.name))


def catalog_csv_metadata_json(
    metadata: CatalogCsvMetadata, *, indent: int | None = 2
) -> bytes:
    payload = metadata.model_dump(mode="json", exclude_none=True)
    return (
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=indent,
            sort_keys=True,
            separators=(",", ":") if indent is None else None,
        )
        + "\n"
    ).encode()


def load_catalog_csv(metadata_data: bytes, records_data: bytes) -> CatalogFile:
    if len(metadata_data) + len(records_data) > MAX_CATALOG_CSV_BYTES:
        raise CatalogCsvError(
            "CATALOG_CSV_BUNDLE_TOO_LARGE",
            f"catalog CSV bundle exceeds {MAX_CATALOG_CSV_BYTES} bytes",
        )
    metadata = parse_catalog_metadata(metadata_data)
    if _digest(records_data) != metadata.records_file_hash:
        raise CatalogCsvError(
            "CATALOG_CSV_RECORDS_HASH_MISMATCH",
            "catalog records file does not match the metadata hash",
        )
    records = parse_catalog_records(records_data)
    if len(records) != metadata.row_count:
        raise CatalogCsvError(
            "CATALOG_CSV_ROW_COUNT_MISMATCH",
            "catalog records row count does not match the metadata",
        )
    keys = tuple(
        (entry.record.record_id, entry.record.record_version) for entry in records
    )
    if len(keys) != len(set(keys)):
        raise CatalogCsvError(
            "CATALOG_CSV_RECORD_DUPLICATE",
            "catalog record ID and version pairs must be unique",
        )
    try:
        catalog = CatalogFile(manifest=metadata.manifest, records=records)
    except ValueError as exc:
        raise CatalogCsvError(
            "CATALOG_CSV_CATALOG_INVALID",
            "catalog CSV records do not form a valid catalog",
        ) from exc
    _verify_catalog_hash(catalog)
    return catalog


def read_catalog_csv(
    metadata_path: str | Path, records_path: str | Path
) -> CatalogFile:
    metadata_data = _read_bounded(metadata_path)
    records_data = _read_bounded(records_path)
    return load_catalog_csv(metadata_data, records_data)


def _records_csv(records: tuple[CatalogFileEntry, ...]) -> bytes:
    rows = tuple(
        (
            entry.record_type,
            entry.review_decision.value,
            entry.record.record_id,
            entry.record.record_version,
            _record_json(entry),
        )
        for entry in records
    )
    return encode_csv(CATALOG_CSV_COLUMNS, rows)


def _record_json(entry: CatalogFileEntry) -> str:
    payload = entry.record.model_dump(mode="json", exclude_none=True)
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _verify_catalog_hash(catalog: CatalogFile) -> None:
    payload = catalog.model_dump(mode="json", exclude_none=True)
    actual = catalog_content_hash(payload)
    if actual != catalog.manifest.content_hash:
        raise CatalogCsvError(
            "CATALOG_CSV_CATALOG_HASH_MISMATCH",
            "catalog manifest hash does not match the canonical records",
        )


def _read_bounded(path: str | Path) -> bytes:
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_CATALOG_CSV_BYTES + 1)
    if len(data) > MAX_CATALOG_CSV_BYTES:
        raise CatalogCsvError(
            "CATALOG_CSV_FILE_TOO_LARGE",
            f"catalog exchange file exceeds {MAX_CATALOG_CSV_BYTES} bytes",
        )
    return data


def _digest(data: bytes) -> str:
    return f"sha256:{hashlib.sha256(data).hexdigest()}"


__all__ = [
    "CATALOG_CSV_COLUMNS",
    "CATALOG_CSV_METADATA_FILENAME",
    "CATALOG_CSV_RECORDS_FILENAME",
    "MAX_CATALOG_CSV_BYTES",
    "MAX_CATALOG_CSV_ROWS",
    "CatalogCsvError",
    "catalog_csv_files",
    "catalog_csv_metadata_json",
    "load_catalog_csv",
    "read_catalog_csv",
]
