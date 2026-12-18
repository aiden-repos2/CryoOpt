import json
import math
import sys
from pathlib import Path

import pytest
from tests.reproducibility_support import sealed_run
from tests.unit._desktop_workspace_fixture import LAUNCHER
from tests.unit._desktop_workspace_fixture import owned_workspace as owned_workspace
from tests.unit.test_desktop_replacement import _bundle, _record
from tools.desktop import replacement_results, verify_bundle
from tools.desktop.build_inventory import bundle_inventory, file_hash

from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.run import AnalysisRun
from cryoopt.io.model_evidence import _snapshots
from cryoopt.io.project_json import canonical_project_json
from cryoopt.io.run_integrity import (
    identities_match,
    result_fingerprint,
    run_checksum,
    seal_analysis_run,
)
from cryoopt.io.run_json import analysis_run_json, load_analysis_run


def _new_version(previous: AnalysisRun) -> AnalysisRun:
    return seal_analysis_run(
        previous.model_copy(
            update={
                "engine": previous.engine.model_copy(
                    update={"package_version": "0.2.0"}
                )
            }
        )
    )


def _changed_result(run: AnalysisRun, change: str) -> AnalysisRun:
    cable = run.cable_results[0]
    if change == "numeric":
        assert cable.trade is not None and cable.trade.mass_kg is not None
        trade = cable.trade.model_copy(
            update={"mass_kg": math.nextafter(cable.trade.mass_kg, math.inf)}
        )
        cable = cable.model_copy(update={"trade": trade})
    elif change == "status":
        cable = cable.model_copy(update={"evidence_status": EvidenceStatus.UNREVIEWED})
    else:
        return run
    return seal_analysis_run(run.model_copy(update={"cable_results": (cable,)}))


@pytest.mark.parametrize("change", ("none", "numeric", "status", "model-policy"))
def test_cross_version_replacement_keeps_original_identities_and_exact_science(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    change: str,
) -> None:
    previous_run = sealed_run(0)
    current_run = _changed_result(_new_version(previous_run), change)
    previous_data = analysis_run_json(previous_run)
    current_data = analysis_run_json(current_run)
    assert load_analysis_run(previous_data) == previous_run
    assert load_analysis_run(current_data) == current_run
    assert previous_run.result_fingerprint != current_run.result_fingerprint
    assert previous_run.checksum != current_run.checksum
    assert previous_run.input.input_fingerprint == current_run.input.input_fingerprint

    previous = _bundle(tmp_path / "previous", b"previous original")
    current = _bundle(tmp_path / "current", b"current original")
    output = tmp_path / "verification"
    opened: list[Path | None] = []

    def smoke(
        bundle: Path,
        destination: Path,
        workspace: Path,
        platform: str | None,
        *,
        project: Path | None = None,
    ) -> int:
        opened.append(project)
        _record(destination, previous_run if project is None else current_run, project)
        if project is not None and change == "model-policy":
            path = destination / "analysis-run.json"
            payload = json.loads(path.read_bytes())
            payload["numerical_policy"]["policy_version"] += 1
            path.write_text(json.dumps(payload))
        return 0

    monkeypatch.setattr(verify_bundle, "smoke", smoke)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "verify",
            "--bundle",
            str(current),
            "--upgrade-from",
            str(previous),
            "--output",
            str(output),
        ],
    )

    assert verify_bundle.main() == (0 if change == "none" else 1)

    prior_project = output / "before-upgrade/saved-project.json"
    assert opened == [None, prior_project]
    assert prior_project.read_bytes() == canonical_project_json(
        previous_run.input.source_project_snapshot
    )
    assert (output / "before-upgrade/analysis-run.json").read_bytes() == previous_data
    if change != "model-policy":
        assert (output / "smoke/analysis-run.json").read_bytes() == current_data
    assert analysis_run_json(previous_run) == previous_data
    assert analysis_run_json(current_run) == current_data
    assert (previous / LAUNCHER).read_bytes() == b"previous original"
    assert (current / LAUNCHER).read_bytes() == b"current original"
    assert json.loads(
        (output / "previous-tested-bundle.json").read_text()
    ) == bundle_inventory(previous)
    assert json.loads((output / "tested-bundle.json").read_text()) == bundle_inventory(
        current
    )
    report = json.loads((output / "verification.json").read_text())
    assert report["previous_bundle_path"] == str(previous)
    assert report["previous_installed_copy_matches"] is True
    assert report["previous_project_unchanged"] is True
    assert report["previous_project_hash"] == file_hash(prior_project)
    assert report["temporary_install_cleaned"] == (change == "none")
    assert report.get("removed_from_install_path", False) == (change == "none")
    assert report["workspace_retained"] == (change != "none")
    if change == "none":
        assert report["status"] == "passed"
        assert report["previous_project_reopened"] is True
        assert report["scientific_result_preserved"] is True
        assert report["previous_run_checksum"] == previous_run.checksum
        assert report["current_run_checksum"] == current_run.checksum
        assert report["previous_result_fingerprint"] == previous_run.result_fingerprint
        assert report["current_result_fingerprint"] == current_run.result_fingerprint
        assert report["previous_package_version"] == previous_run.engine.package_version
        assert report["current_package_version"] == "0.2.0"
        assert report["scientific_result_diff"] == (
            "exact saved-output projections; engine version excluded"
        )
        assert "different-version bundle replacement" in report["upgrade"]
        assert "no schema migration claimed" in report["upgrade"]
    else:
        assert report["status"] == "failed"
        assert report.get("previous_project_reopened") is not True
        assert report.get("scientific_result_preserved") is not True
        expected_error = (
            "strict schema" if change == "model-policy" else "scientific result"
        )
        assert expected_error in report["error"]


def test_same_version_replacement_requires_original_result_fingerprint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unexpected_projection(run: AnalysisRun) -> dict[str, str]:
        raise AssertionError("same-version replacement must use the result fingerprint")

    monkeypatch.setattr(
        replacement_results, "compatibility_values", unexpected_projection
    )
    baseline = sealed_run(0)
    assert replacement_results.scientific_results_match(baseline, sealed_run(1))
    assert not replacement_results.scientific_results_match(
        baseline, _changed_result(baseline, "numeric")
    )


def test_upgrade_accepts_only_the_registered_card_change() -> None:
    baseline = sealed_run(0)
    versions = {s.model_id: s.model_version for s in baseline.evidence_snapshot}
    original = _snapshots(versions, 1, None, original=True)
    prior = seal_analysis_run(
        baseline.model_copy(update={"evidence_snapshot": original})
    )
    current = _new_version(baseline)
    saved = analysis_run_json(prior)
    assert prior.evidence_snapshot != current.evidence_snapshot
    assert load_analysis_run(saved) == prior
    assert replacement_results.scientific_results_match(prior, current)
    assert analysis_run_json(prior) == saved
    assert not replacement_results.scientific_results_match(prior, baseline)
    assert not replacement_results.scientific_results_match(current, prior)
    for change in ("numeric", "status"):
        assert not replacement_results.scientific_results_match(
            prior, _changed_result(current, change)
        )
    mixed = (original[0], *current.evidence_snapshot[1:])
    assert mixed != current.evidence_snapshot and mixed != original
    edited = prior.model_copy(update={"evidence_snapshot": mixed})
    assert not replacement_results.scientific_results_match(edited, current)
    edited = edited.model_copy(
        update={"result_fingerprint": result_fingerprint(edited)}
    )
    edited = edited.model_copy(update={"artifact_hash": run_checksum(edited)})
    assert identities_match(edited)
    assert not replacement_results.scientific_results_match(edited, current)
