from pathlib import Path

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.application.reference_projects import (
    REFERENCE_PROJECT_IDS,
    load_reference_project,
    reference_project_bytes,
)
from cryoopt.contracts.run import AnalysisRun

ROOT = Path(__file__).parents[2]


def test_packaged_reference_is_the_published_first_slice() -> None:
    expected = (ROOT / "examples/first_slice/project.json").read_bytes()

    assert REFERENCE_PROJECT_IDS == ("first-slice", "wiring-comparison")
    assert reference_project_bytes("wiring") == reference_project_bytes(
        "wiring-comparison"
    )
    assert reference_project_bytes() == expected
    assert load_reference_project().project_id == "first-slice"


def test_packaged_reference_runs_without_a_source_path() -> None:
    outcome = analyze_project_bytes(reference_project_bytes())

    assert isinstance(outcome, AnalysisRun)
    assert outcome.input.project_id == "first-slice"
