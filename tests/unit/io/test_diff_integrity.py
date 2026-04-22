from datetime import UTC, datetime

from tests.unit.io.diff_support import HASHES, diff_fixture

from cryoopt.contracts.diagnostics import Severity
from cryoopt.contracts.diff import (
    ReportOutcomeReference,
    RunOutcomeReference,
    ScenarioDiff,
)
from cryoopt.contracts.run import EngineIdentity, RunEnvironment
from cryoopt.contracts.validation import ValidationStatus
from cryoopt.io.diff_integrity import (
    diff_checksum,
    diff_checksums_match,
    diff_fingerprint,
    seal_scenario_diff,
)


def _with_basis_updates(
    diff: ScenarioDiff,
    **updates: object,
) -> tuple[RunOutcomeReference | ReportOutcomeReference, ...]:
    outcomes = diff.scenario_outcomes
    return tuple(
        item.model_copy(update={"basis": item.basis.model_copy(update=updates)})
        for item in outcomes
    )


def test_sealing_derives_both_identities_without_mutating_the_draft() -> None:
    sealed = diff_fixture()
    draft = sealed.model_copy(
        update={"comparison_fingerprint": HASHES[0], "artifact_hash": HASHES[0]}
    )

    resealed = seal_scenario_diff(draft)

    assert resealed is not draft
    assert draft.diff_fingerprint == HASHES[0]
    assert resealed.diff_fingerprint == diff_fingerprint(resealed)
    assert resealed.checksum == diff_checksum(resealed)
    assert diff_checksums_match(resealed)


def test_volatile_instance_and_prose_fields_do_not_change_scientific_identity() -> None:
    original = diff_fixture()
    outcomes = tuple(
        item.model_copy(
            update={
                "run_id": f"alternate-{item.scenario_id}",
                "artifact_hash": HASHES[12],
            }
        )
        for item in original.scenario_outcomes
        if isinstance(item, RunOutcomeReference)
    )
    diagnostic = original.diagnostics[0].model_copy(
        update={"message": "Different prose.", "remedy": "Different remedy."}
    )
    variant = original.model_copy(
        update={
            "comparison_id": "diff-volatile",
            "created_at_utc": datetime(2026, 8, 5, 12, tzinfo=UTC),
            "scenario_outcomes": outcomes,
            "diagnostics": (diagnostic,),
            "environment": RunEnvironment(
                python_version="3.13.0",
                platform="different-platform",
                dependencies=("pydantic==2.11",),
                locale="en_US",
            ),
        }
    )

    assert diff_fingerprint(variant) == original.diff_fingerprint
    resealed = seal_scenario_diff(variant)
    assert resealed.diff_fingerprint == original.diff_fingerprint
    assert resealed.checksum != original.checksum


def test_report_instance_identity_is_volatile_but_report_status_is_stable() -> None:
    original = diff_fixture(report_candidate=True)
    report = original.scenario_outcomes[1]
    assert isinstance(report, ReportOutcomeReference)
    volatile = report.model_copy(
        update={"report_id": "report-new", "artifact_hash": HASHES[14]}
    )
    stable_change = report.model_copy(update={"status": ValidationStatus.INVALID})

    volatile_diff = original.model_copy(
        update={"scenario_outcomes": (original.scenario_outcomes[0], volatile)}
    )
    changed_diff = original.model_copy(
        update={
            "scenario_outcomes": (
                original.scenario_outcomes[0],
                stable_change,
            )
        }
    )

    assert diff_fingerprint(volatile_diff) == (original.diff_fingerprint)
    assert diff_fingerprint(changed_diff) != (original.diff_fingerprint)


def test_stable_scientific_and_diagnostic_fields_change_fingerprint() -> None:
    original = diff_fixture()
    run = original.scenario_outcomes[1]
    assert isinstance(run, RunOutcomeReference)
    changed_run = run.model_copy(update={"result_fingerprint": HASHES[15]})
    changed_context = original.diagnostics[0].model_copy(
        update={"context": {"stable_reason": "changed"}}
    )
    changed_severity = original.diagnostics[0].model_copy(
        update={"severity": Severity.INFO}
    )
    changed_project_fingerprint = HASHES[15]
    project_outcomes = _with_basis_updates(
        original, project_fingerprint=changed_project_fingerprint
    )
    changed_source_hash = HASHES[13]
    source_outcomes = _with_basis_updates(
        original, source_artifact_hash=changed_source_hash
    )
    changed_engine = EngineIdentity(package_version="0.2.0", build_id="build-1")
    engine_outcomes = _with_basis_updates(original, engine=changed_engine)

    variants = (
        original.model_copy(
            update={
                "project_fingerprint": changed_project_fingerprint,
                "scenario_outcomes": project_outcomes,
            }
        ),
        original.model_copy(
            update={
                "source_artifact_hash": changed_source_hash,
                "scenario_outcomes": source_outcomes,
            }
        ),
        original.model_copy(
            update={"engine": changed_engine, "scenario_outcomes": engine_outcomes}
        ),
        original.model_copy(
            update={"scenario_outcomes": (original.scenario_outcomes[0], changed_run)}
        ),
        original.model_copy(update={"diagnostics": (changed_context,)}),
        original.model_copy(update={"diagnostics": (changed_severity,)}),
    )

    assert all(diff_fingerprint(item) != original.diff_fingerprint for item in variants)


def test_document_hash_covers_volatile_fields_and_diff_fingerprint() -> None:
    original = diff_fixture()
    changed_id = original.model_copy(update={"comparison_id": "diff-new"})
    changed_fingerprint = original.model_copy(
        update={"comparison_fingerprint": HASHES[15]}
    )

    assert diff_checksum(changed_id) != original.checksum
    assert diff_checksum(changed_fingerprint) != original.checksum
    assert not diff_checksums_match(changed_id)
