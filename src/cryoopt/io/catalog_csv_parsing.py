"""Strict bounded parsing for the catalog CSV exchange files."""

import csv
import io
import json
from collections.abc import Iterator
from contextlib import contextmanager
from threading import RLock

from cryoopt.contracts.catalog_file import (
    MAX_CATALOG_CSV_ROWS,
    CatalogCsvMetadata,
    CatalogFileEntry,
    validate_catalog_file_entry_json,
)
from cryoopt.io.catalog_json import load_catalog_json

MAX_CATALOG_CSV_BYTES = 50 * 1024 * 1024
CATALOG_CSV_COLUMNS = (
    "record_type",
    "review_decision",
    "record_id",
    "record_version",
    "record_json",
)
_FIELD_LIMIT_LOCK = RLock()


class CatalogCsvError(ValueError):
    """A catalog CSV bundle is malformed or fails integrity checks."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def parse_catalog_metadata(data: bytes) -> CatalogCsvMetadata:
    _require_size(data)
    try:
        document = load_catalog_json(data)
        if type(document.get("exchange_schema_version")) is not int or (
            document["exchange_schema_version"] != 1
        ):
            raise ValueError("catalog CSV exchange version must be explicit")
        return CatalogCsvMetadata.model_validate_json(data, strict=True)
    except ValueError as exc:
        raise CatalogCsvError(
            "CATALOG_CSV_METADATA_INVALID",
            "catalog CSV metadata is not a strict version-1 document",
        ) from exc


def parse_catalog_records(data: bytes) -> tuple[CatalogFileEntry, ...]:
    _require_size(data)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CatalogCsvError(
            "CATALOG_CSV_UTF8_INVALID", "catalog records are not valid UTF-8"
        ) from exc
    with _catalog_field_limit():
        return _parse_table(text)


def _parse_table(text: str) -> tuple[CatalogFileEntry, ...]:
    try:
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        header = tuple(next(reader))
        _validate_header(header)
        records: list[CatalogFileEntry] = []
        for row_number, row in enumerate(reader, start=2):
            if len(records) >= MAX_CATALOG_CSV_ROWS:
                raise CatalogCsvError(
                    "CATALOG_CSV_ROW_LIMIT",
                    f"catalog records exceed {MAX_CATALOG_CSV_ROWS} rows",
                )
            records.append(_parse_row(tuple(row), row_number))
    except StopIteration as exc:
        raise CatalogCsvError(
            "CATALOG_CSV_HEADER_MISSING", "catalog records header is missing"
        ) from exc
    except csv.Error as exc:
        raise CatalogCsvError(
            "CATALOG_CSV_INVALID", "catalog records CSV is malformed"
        ) from exc
    return tuple(records)


@contextmanager
def _catalog_field_limit() -> Iterator[None]:
    # csv's process-wide default is smaller than supported tabulated records.
    with _FIELD_LIMIT_LOCK:
        original = csv.field_size_limit()
        csv.field_size_limit(max(original, MAX_CATALOG_CSV_BYTES))
        try:
            yield
        finally:
            csv.field_size_limit(original)


def _validate_header(header: tuple[str, ...]) -> None:
    if len(header) != len(set(header)):
        raise CatalogCsvError(
            "CATALOG_CSV_HEADER_DUPLICATE", "catalog CSV headers must be unique"
        )
    unknown = tuple(sorted(set(header) - set(CATALOG_CSV_COLUMNS)))
    if unknown:
        raise CatalogCsvError(
            "CATALOG_CSV_HEADER_UNKNOWN",
            f"unknown catalog CSV header: {unknown[0]}",
        )
    if header != CATALOG_CSV_COLUMNS:
        raise CatalogCsvError(
            "CATALOG_CSV_HEADER_INVALID",
            "catalog CSV headers must exactly match the version-1 order",
        )


def _parse_row(row: tuple[str, ...], row_number: int) -> CatalogFileEntry:
    if len(row) != len(CATALOG_CSV_COLUMNS):
        raise CatalogCsvError(
            "CATALOG_CSV_ROW_INVALID",
            f"catalog CSV row {row_number} has the wrong field count",
        )
    record_type, review, record_id, record_version, payload_text = row
    try:
        payload = load_catalog_json(payload_text.encode("utf-8"))
        envelope = json.dumps(
            {
                "record_type": record_type,
                "review_decision": review,
                "record": payload,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        entry = validate_catalog_file_entry_json(envelope)
    except (RecursionError, ValueError) as exc:
        raise CatalogCsvError(
            "CATALOG_CSV_RECORD_INVALID",
            f"catalog CSV row {row_number} has an invalid record payload",
        ) from exc
    identity = (entry.record.record_id, entry.record.record_version)
    if identity != (record_id, record_version):
        raise CatalogCsvError(
            "CATALOG_CSV_IDENTITY_MISMATCH",
            f"catalog CSV row {row_number} identity columns contradict its payload",
        )
    return entry


def _require_size(data: bytes) -> None:
    if len(data) > MAX_CATALOG_CSV_BYTES:
        raise CatalogCsvError(
            "CATALOG_CSV_FILE_TOO_LARGE",
            f"catalog exchange file exceeds {MAX_CATALOG_CSV_BYTES} bytes",
        )


__all__ = [
    "CATALOG_CSV_COLUMNS",
    "MAX_CATALOG_CSV_BYTES",
    "CatalogCsvError",
    "parse_catalog_metadata",
    "parse_catalog_records",
]
