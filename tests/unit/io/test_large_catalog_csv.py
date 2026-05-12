import csv
import json
from pathlib import Path

from cryoopt.contracts.catalog_file import CatalogFile
from cryoopt.io.catalog_csv import catalog_csv_files, load_catalog_csv
from cryoopt.io.catalog_json import catalog_content_hash


def test_csv_round_trip_accepts_large_supported_conductivity_curve() -> None:
    project = json.loads(
        (Path(__file__).parents[3] / "examples/first_slice/project.json").read_bytes()
    )
    material = project["scenarios"][0]["system"]["thermal_paths"][0]["material"]
    material["conductivity_model"] = {
        "model_kind": "log_log_table",
        "knots": [
            {
                "temperature": {"value": index + 1.0, "unit": "K"},
                "conductivity": {"value": 1.0, "unit": "W/(m*K)"},
            }
            for index in range(2000)
        ],
    }
    catalog = CatalogFile.model_validate_json(
        json.dumps(
            {
                "manifest": {
                    "catalog_id": "large-material",
                    "catalog_version": "1.0.0",
                    "content_hash": "sha256:" + "0" * 64,
                    "source_kind": "bundled",
                    "expected_evidence_status": "unreviewed",
                    "expected_licensing_status": "approved",
                },
                "records": [
                    {
                        "record_type": "material",
                        "review_decision": "approved",
                        "record": material,
                    }
                ],
            }
        ),
        strict=True,
    )
    manifest = catalog.manifest.model_copy(
        update={
            "content_hash": catalog_content_hash(
                catalog.model_dump(mode="json", exclude_none=True)
            ),
        }
    )
    catalog = catalog.model_copy(update={"manifest": manifest})
    files = {item.name: item.data for item in catalog_csv_files(catalog)}
    original_limit = csv.field_size_limit()

    assert len(files["catalog.records.csv"]) > 131_072
    restored = load_catalog_csv(
        files["catalog.metadata.json"], files["catalog.records.csv"]
    )

    assert restored == catalog
    assert csv.field_size_limit() == original_limit
