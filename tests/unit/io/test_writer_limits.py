import json
from pathlib import Path

import pytest
from tests.unit.io.diff_support import diff_fixture
from tests.unit.io.test_catalog_csv import _catalog

from cryoopt import AnalysisRun, analyze_project_bytes, validate_project_bytes
from cryoopt.cli import app
from cryoopt.io import (
    catalog_csv,
    catalog_json,
    diff_json,
    run_json,
    validation_json,
)


@pytest.mark.parametrize("kind", ("run", "diff", "validation"))
def test_atomic_writers_reject_oversized_documents_before_replacement(
    kind: str,
    reference_bytes: bytes,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    destination = tmp_path / "preserve.json"
    destination.write_bytes(b"existing user file")
    if kind == "run":
        run = analyze_project_bytes(reference_bytes)
        assert isinstance(run, AnalysisRun)
        monkeypatch.setattr(run_json, "MAX_RUN_BYTES", 100)
        with pytest.raises(run_json.RunJsonError) as raised:
            run_json.write_analysis_run(destination, run)
        assert raised.value.code == "RUN_FILE_TOO_LARGE"
    elif kind == "diff":
        diff = diff_fixture()
        monkeypatch.setattr(diff_json, "MAX_DIFF_BYTES", 100)
        with pytest.raises(diff_json.DiffJsonError) as diff_error:
            diff_json.write_scenario_diff(destination, diff)
        assert diff_error.value.code == "COMPARISON_FILE_TOO_LARGE"
    else:
        report = validate_project_bytes(reference_bytes)
        monkeypatch.setattr(validation_json, "MAX_VALIDATION_REPORT_BYTES", 100)
        with pytest.raises(validation_json.ValidationJsonError) as validation_error:
            validation_json.write_validation_report(destination, report)
        assert validation_error.value.code == "VALIDATION_FILE_TOO_LARGE"

    assert destination.read_bytes() == b"existing user file"
    assert tuple(tmp_path.iterdir()) == (destination,)


def test_catalog_writers_reject_exports_above_their_reader_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    catalog = _catalog()
    monkeypatch.setattr(catalog_json, "MAX_CATALOG_BYTES", 100)
    with pytest.raises(catalog_json.CatalogJsonError) as json_error:
        catalog_json.canonical_catalog_json(catalog)
    assert json_error.value.code == "CATALOG_FILE_TOO_LARGE"

    monkeypatch.setattr(catalog_csv, "MAX_CATALOG_CSV_BYTES", 100)
    with pytest.raises(catalog_csv.CatalogCsvError) as csv_error:
        catalog_csv.catalog_csv_files(catalog)
    assert csv_error.value.code == "CATALOG_CSV_BUNDLE_TOO_LARGE"


def test_cli_serialization_failure_is_an_explained_output_error(
    reference_bytes: bytes,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    project = tmp_path / "project.json"
    project.write_bytes(reference_bytes)
    output = tmp_path / "run.json"
    monkeypatch.setattr(run_json, "MAX_RUN_BYTES", 100)

    exit_code = app.main(["analyze", str(project), "--output", str(output)])

    assert exit_code == 7
    envelope = json.loads(capsys.readouterr().out)
    assert envelope["status"] == "output_error"
    assert envelope["message"] == "run exceeds 100 bytes"
    assert not output.exists()
