import hashlib
import json
from importlib.resources import files
from pathlib import Path
from typing import Any, cast

import pytest

from cryoopt.application.model_evidence import (
    ModelEvidenceUnavailableError,
    load_model_evidence_snapshots,
)
from cryoopt.contracts.provenance import EvidenceStatus

ROOT = Path(__file__).parents[2]
MODEL_IDS = (
    "SM-BAL-001",
    "SM-CAP-001",
    "SM-CBL-001",
    "SM-CND-001",
    "SM-ELC-001",
    "SM-FIX-001",
    "SM-NET-001",
    "SM-RAD-001",
)


def test_packaged_manifest_pins_current_draft_sources() -> None:
    payload = (
        files("cryoopt").joinpath("resources", "model_evidence.v1.json").read_bytes()
    )
    manifest = cast(dict[str, Any], json.loads(payload))
    source = ROOT / "docs/science/model_sources.json"

    assert manifest["source_manifest_id"] == "EV-G0-DRAFT-001"
    assert manifest["source_manifest_version"] in source.read_text(encoding="utf-8")
    assert manifest["evidence_status"] == "not_assessed"
    assert manifest["review_decision"] == "pending"

    models = cast(list[dict[str, str]], manifest["models"])
    assert tuple(model["model_id"] for model in models) == MODEL_IDS
    for model in models:
        card = ROOT / (f"model_cards/{model['model_id']}_v{model['card_version']}.md")
        assert model["card_hash"] == _hash(card)


def test_study_profile_pins_distinct_draft_cards_and_source() -> None:
    payload = (
        files("cryoopt").joinpath("resources", "model_evidence.v2_1.json").read_bytes()
    )
    manifest = cast(dict[str, Any], json.loads(payload))
    source = ROOT / "docs/science/PHASE3_SOURCE_REGISTER_0.2.0-draft.2.md"

    assert manifest["source_manifest_id"] == "EV-P3-DRAFT-002"
    assert manifest["source_manifest_version"] in source.read_text(encoding="utf-8")
    assert manifest["evidence_status"] == "not_assessed"
    assert manifest["review_decision"] == "pending"
    models = cast(list[dict[str, str]], manifest["models"])
    assert tuple(model["model_id"] for model in models) == (
        "SM-CIR-001",
        "SM-CST-001",
        "SM-ENV-001",
        "SM-FIT-001",
        "SM-QUB-001",
    )
    assert len({model["card_hash"] for model in models}) == len(models)
    for model in models:
        card = ROOT / (f"model_cards/{model['model_id']}_v{model['card_version']}.md")
        assert model["card_hash"] == _hash(card)


def test_selected_snapshots_are_exact_ordered_and_not_assessed() -> None:
    snapshots = load_model_evidence_snapshots(
        {"SM-RAD-001": "1.0.0", "SM-BAL-001": "1.0.0"}
    )

    assert tuple(item.model_id for item in snapshots) == (
        "SM-BAL-001",
        "SM-RAD-001",
    )
    assert all(item.model_version == "1.0.0" for item in snapshots)
    assert all(
        item.model_card.status is EvidenceStatus.NOT_ASSESSED for item in snapshots
    )
    assert all(item.validation_evidence == () for item in snapshots)
    assert "review is pending" in snapshots[0].model_card.applicability_note


@pytest.mark.parametrize(
    "selection",
    (
        {"SM-UNKNOWN-001": "1.0.0"},
        {"SM-BAL-001": "2.0.0"},
    ),
)
def test_unpinned_model_or_version_fails_closed(
    selection: dict[str, str],
) -> None:
    with pytest.raises(ModelEvidenceUnavailableError, match="No packaged evidence"):
        load_model_evidence_snapshots(selection)


def _hash(path: Path) -> str:
    return f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}"
