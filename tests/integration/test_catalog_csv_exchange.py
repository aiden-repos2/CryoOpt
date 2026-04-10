from pathlib import Path

from cryoopt.application.validate_project import validate_project_file
from cryoopt.catalogs.registry import CatalogRegistry
from cryoopt.catalogs.snapshots import CatalogRecordEntry, CatalogSnapshot
from cryoopt.contracts.validation import ValidationStatus
from cryoopt.io.catalog_csv import catalog_csv_files, read_catalog_csv
from cryoopt.io.catalog_json import load_catalog_file

ROOT = Path(__file__).parents[2]
PROJECT = ROOT / "examples/golden/gld_009/project.json"
CATALOG = ROOT / "examples/golden/gld_009/catalog.json"


def test_csv_exchange_restores_a_catalog_usable_by_project_validation(
    tmp_path: Path,
) -> None:
    source = load_catalog_file(CATALOG.read_bytes())
    files = catalog_csv_files(source)
    paths: dict[str, Path] = {}
    for item in files:
        path = tmp_path / item.name
        path.write_bytes(item.data)
        paths[item.name] = path

    restored = read_catalog_csv(
        paths["catalog.metadata.json"], paths["catalog.records.csv"]
    )
    snapshot = CatalogSnapshot(
        restored.manifest,
        tuple(
            CatalogRecordEntry(item.record, item.review_decision)
            for item in restored.records
        ),
    )
    registry = CatalogRegistry().register(snapshot)

    report = validate_project_file(PROJECT, catalog_registry=registry)

    assert restored == source
    assert report.status is ValidationStatus.VALID
