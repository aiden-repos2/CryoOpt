import json
from typing import Any

import pytest
from pydantic import ValidationError

from cryoopt.contracts.project import SystemProject
from cryoopt.immutable import FrozenDict, FrozenList, deep_thaw


def test_frozen_containers_do_not_alias_mutable_sources() -> None:
    source: dict[str, Any] = {
        "series": ["heat"],
        "style": {"unit": "W"},
    }
    frozen = FrozenDict(source)

    source["series"].append("capacity")
    source["style"]["unit"] = "mW"

    assert deep_thaw(frozen) == {"series": ["heat"], "style": {"unit": "W"}}


def test_validated_model_copy_deeply_freezes_updates(
    reference_bytes: bytes,
) -> None:
    project = SystemProject.model_validate_json(reference_bytes)
    copied = project.model_copy(
        update={"display_preferences": {"series": ["heat"]}}
    )

    assert isinstance(copied.display_preferences, FrozenDict)
    assert isinstance(copied.display_preferences["series"], FrozenList)
    assert json.loads(copied.model_dump_json())["display_preferences"] == {
        "series": ["heat"]
    }
    with pytest.raises(ValidationError):
        project.model_copy(update={"project_id": " invalid "})
