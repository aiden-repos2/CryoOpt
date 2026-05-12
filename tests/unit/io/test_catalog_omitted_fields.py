import json

import pytest
from tests.unit.io.test_catalog_json import _document

from cryoopt.io.catalog_csv import catalog_csv_files, load_catalog_csv
from cryoopt.io.catalog_json import (
    canonical_catalog_json,
    catalog_content_hash,
    load_catalog_file,
)


@pytest.mark.parametrize("explicit_null", (False, True))
def test_catalog_exchange_preserves_omitted_defaults_and_explicit_nulls(
    explicit_null: bool,
) -> None:
    document = _document()
    del document["records"][0]["record"]["source_kind"]
    if explicit_null:
        document["manifest"]["source_kind"] = "bundled"
        document["manifest"]["resource_path"] = None
    document["manifest"]["content_hash"] = catalog_content_hash(document)
    catalog = load_catalog_file(json.dumps(document).encode())

    encoded = canonical_catalog_json(catalog)
    assert load_catalog_file(encoded) == catalog
    assert catalog_content_hash(json.loads(encoded)) == catalog.manifest.content_hash
    files = {item.name: item.data for item in catalog_csv_files(catalog)}
    assert load_catalog_csv(
        files["catalog.metadata.json"], files["catalog.records.csv"]
    ) == catalog
