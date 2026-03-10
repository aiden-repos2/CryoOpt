from dataclasses import FrozenInstanceError

import pytest
from pydantic import ValidationError

from cryoopt.contracts.contributions import (
    Contribution,
    LedgerEntry,
    ResolvedDataReference,
)
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    ContributionStatus,
    RequirementClass,
)
from cryoopt.domain.context import AnalysisContext
from cryoopt.domain.project import CanonicalObject, NormalizedProject
from cryoopt.domain.system import (
    AnalysisSettings,
    ModelPolicyInputs,
    ScenarioInputs,
    SystemInputs,
)


def _contribution(status: ContributionStatus) -> Contribution:
    has_value = status is ContributionStatus.VALID
    return Contribution(
        contribution_id="contribution-1",
        owner_id="support-1",
        requirement=RequirementClass.REQUIRED,
        status=status,
        model_id="SM-CND-001",
        model_version="1.0.0",
        data_references=(
            ResolvedDataReference(
                record_id="material-1",
                record_version="1.0.0",
                content_hash=f"sha256:{'0' * 64}",
            ),
        ),
        endpoint_node_ids=("ambient", "stage-4k"),
        heat_current_w=0.001 if has_value else None,
        ledger_entries=(
            LedgerEntry(node_id="ambient", signed_heat_w=-0.001),
            LedgerEntry(node_id="stage-4k", signed_heat_w=0.001),
        )
        if has_value
        else (),
        applicability_status=ApplicabilityStatus.APPLICABLE,
        evidence_status=EvidenceStatus.NOT_ASSESSED,
    )


def test_contribution_payload_matches_status() -> None:
    valid = _contribution(ContributionStatus.VALID)
    assert valid.heat_current_w == 0.001
    payload = valid.model_dump()
    payload["status"] = ContributionStatus.INVALID
    with pytest.raises(ValidationError, match="only valid contributions"):
        Contribution.model_validate(payload)


def test_contribution_rejects_ambiguous_locations() -> None:
    payload = _contribution(ContributionStatus.VALID).model_dump()
    payload["receiving_stage_id"] = "stage-4k"
    with pytest.raises(ValidationError, match="one path or receiving stage"):
        Contribution.model_validate(payload)


def test_contribution_rejects_nonconserved_or_mismatched_ledger() -> None:
    payload = _contribution(ContributionStatus.VALID).model_dump()
    payload["ledger_entries"][1]["signed_heat_w"] = 0.0009

    with pytest.raises(ValidationError, match="ledger values must match"):
        Contribution.model_validate(payload)


def test_analysis_context_is_deeply_immutable() -> None:
    normalized = NormalizedProject("project-1", CanonicalObject(()))
    scenario = ScenarioInputs(
        scenario_id="baseline",
        system=SystemInputs((), (), (), ()),
        analysis_settings=AnalysisSettings(None, ()),
        model_policy=ModelPolicyInputs("NUM-001", 1, "1.0.0", ()),
    )
    context = AnalysisContext(normalized, scenario, "sha256:source", "sha256:input")
    assert context.scenario_id == "baseline"
    with pytest.raises(FrozenInstanceError):
        context.scenario.__setattr__("scenario_id", "changed")
