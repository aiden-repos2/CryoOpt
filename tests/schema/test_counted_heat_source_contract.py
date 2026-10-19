import json

import pytest
from pydantic import ValidationError
from tests.unit._counted_fixture import source_document

from cryoopt.contracts.heat_sources import CountedEmpiricalHeatSource


@pytest.mark.parametrize("count", [0, -1, 1.5, True, "24", None])
def test_count_is_a_strict_positive_integer(count: object) -> None:
    document = source_document()
    document["count"] = count
    with pytest.raises(ValidationError):
        CountedEmpiricalHeatSource.model_validate_json(json.dumps(document))


@pytest.mark.parametrize(
    "field", ["count", "power_per_line", "source_note", "validity_conditions"]
)
def test_counted_load_required_inputs_have_no_silent_default(field: str) -> None:
    document = source_document()
    del document[field]
    with pytest.raises(ValidationError):
        CountedEmpiricalHeatSource.model_validate_json(json.dumps(document))


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("power_per_line", {"value": -2.5, "unit": "uW"}),
        ("power_per_line", {"value": 2.5, "unit": "K"}),
        ("power_per_line", {"value": float("inf"), "unit": "W"}),
        ("source_note", ""),
        ("validity_conditions", []),
    ),
)
def test_invalid_counted_load_fields_are_rejected(field: str, value: object) -> None:
    document = source_document()
    document[field] = value
    with pytest.raises(ValidationError):
        CountedEmpiricalHeatSource.model_validate_json(json.dumps(document))
