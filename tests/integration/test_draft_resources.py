import json
from pathlib import Path

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.application.validate_project import validate_project_bytes
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.validation import ValidationStatus

ROOT = Path(__file__).parents[2]
CASE = ROOT / "examples/golden/gld_009"


def _draft() -> bytes:
    document = json.loads((CASE / "project.json").read_bytes())
    document["scenarios"] = document["scenarios"][:1]
    return json.dumps(document).encode()


def test_unsaved_bytes_use_explicit_catalog_root_without_creating_project(
    tmp_path: Path,
) -> None:
    (tmp_path / "catalog.json").write_bytes((CASE / "catalog.json").read_bytes())
    source = tmp_path / "unsaved.json"

    report = validate_project_bytes(_draft(), source_path=source)
    outcome = analyze_project_bytes(_draft(), source_path=source)

    assert report.status is ValidationStatus.VALID
    assert isinstance(outcome, AnalysisRun)
    assert not source.exists()


def test_draft_bytes_are_authoritative_not_existing_project_file(
    tmp_path: Path,
) -> None:
    (tmp_path / "catalog.json").write_bytes((CASE / "catalog.json").read_bytes())
    source = tmp_path / "project.json"
    source.write_bytes(b"not a project")

    outcome = analyze_project_bytes(_draft(), source_path=source)

    assert isinstance(outcome, AnalysisRun)
    assert source.read_bytes() == b"not a project"


def test_unsaved_catalogs_are_not_searched_without_explicit_context() -> None:
    assert validate_project_bytes(_draft()).status is ValidationStatus.RESOURCE_ERROR


def test_explicit_root_does_not_relax_catalog_confinement(tmp_path: Path) -> None:
    (tmp_path / "catalog.json").write_bytes((CASE / "catalog.json").read_bytes())
    confined = tmp_path / "confined"
    confined.mkdir()
    (confined / "catalog.json").symlink_to(tmp_path / "catalog.json")

    report = validate_project_bytes(_draft(), source_path=confined / "draft.json")

    assert report.status is ValidationStatus.RESOURCE_ERROR
    assert "CAT_RESOURCE_OUTSIDE_PROJECT" in {item.code for item in report.diagnostics}
