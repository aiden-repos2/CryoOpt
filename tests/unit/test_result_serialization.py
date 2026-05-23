from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.immutable_mapping import FrozenMapping
from cryoopt.contracts.result_serialization import result_json_payload
from cryoopt.json_types import JsonValue


class Leaf(FrozenContract):
    required: int | None
    optional: int | None = None


class Result(FrozenContract):
    child: Leaf
    children: tuple[Leaf, ...]
    keyed: FrozenMapping[str, Leaf]
    authored: FrozenMapping[str, JsonValue]


def test_required_nulls_and_raw_json_preserved_without_mutating_contract() -> None:
    leaf = Leaf(required=None, optional=None)
    result = Result(
        child=leaf,
        children=(leaf, Leaf(required=0, optional=2)),
        keyed={"entry": leaf},
        authored={"explicit_null": None, "nested": [None, {"value": None}]},
    )
    before = result.model_dump_json()
    assert result_json_payload(result) == {
        "child": {"required": None},
        "children": [{"required": None}, {"required": 0, "optional": 2}],
        "keyed": {"entry": {"required": None}},
        "authored": {"explicit_null": None, "nested": [None, {"value": None}]},
    }
    assert result.model_dump_json() == before
