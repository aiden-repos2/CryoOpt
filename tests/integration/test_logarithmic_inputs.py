import json

import pytest

from cryoopt import AnalysisRun, analyze_project_bytes, validate_project_bytes
from cryoopt.contracts.validation import ValidationStatus


def test_authored_dbm_load_reaches_analysis_as_correct_watts(
    reference_bytes: bytes,
) -> None:
    document = json.loads(reference_bytes)
    source = document["scenarios"][0]["system"]["heat_sources"][0]
    source["power"] = {"value": 10.0, "unit": "dBm"}
    encoded = json.dumps(document).encode()

    assert validate_project_bytes(encoded).status is ValidationStatus.VALID
    run = analyze_project_bytes(encoded)

    assert isinstance(run, AnalysisRun)
    contribution = next(
        item for item in run.contributions if item.owner_id == source["source_id"]
    )
    assert contribution.heat_current_w == pytest.approx(0.01, rel=1e-14)
