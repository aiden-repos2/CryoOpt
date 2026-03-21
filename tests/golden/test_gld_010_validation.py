import json
from copy import deepcopy
from typing import Any, cast

from tests.golden.gld_010_support import PROJECT_PATH

from cryoopt.application.validate_project import validate_project_bytes
from cryoopt.contracts.diagnostics import Severity
from cryoopt.contracts.validation import ValidationStatus


def test_gld_010_missing_incremental_classification_is_rejected() -> None:
    source_bytes = PROJECT_PATH.read_bytes()
    source = cast(dict[str, Any], json.loads(source_bytes))
    original = deepcopy(source)
    invalid = deepcopy(source)
    scenarios = cast(list[dict[str, Any]], invalid["scenarios"])
    system = cast(dict[str, Any], scenarios[2]["system"])
    nodes = cast(list[dict[str, Any]], system["nodes"])
    capacity = cast(dict[str, Any], nodes[1]["capacity"])
    accounting = cast(dict[str, Any], capacity["contribution_accounting"])
    del accounting["payload"]
    invalid_bytes = json.dumps(
        invalid, sort_keys=True, separators=(",", ":")
    ).encode()

    report = validate_project_bytes(invalid_bytes)

    assert report.status is ValidationStatus.INVALID
    assert report.project_id is None
    assert report.project_schema_version is None
    assert report.source_project_snapshot is None
    assert report.input_fingerprint is None
    assert report.fingerprint_policy is None
    assert report.highest_severity is Severity.ERROR
    assert len(report.diagnostics) == 1
    diagnostic = report.diagnostics[0]
    assert diagnostic.code == "PROJECT_SCHEMA_INVALID"
    assert diagnostic.severity is Severity.ERROR
    assert diagnostic.path == "/scenarios/2/system"
    assert diagnostic.message == (
        "Value error, stage stage-4k must classify every contribution owner "
        "exactly once"
    )
    assert dict(diagnostic.context) == {"error_type": "value_error"}
    assert diagnostic.object_id is None
    assert source == original
    assert PROJECT_PATH.read_bytes() == source_bytes
