"""Reconcile the exact previous project and saved results after replacement."""

import json
from pathlib import Path
from typing import cast

from cryoopt.contracts.run import AnalysisRun
from cryoopt.io.project_json import read_system_project
from cryoopt.io.run_json import load_analysis_run, read_run_bytes
from tools.desktop.build_inventory import file_hash
from tools.desktop.replacement_results import scientific_results_match


def read_smoke(output: Path) -> tuple[dict[str, object], AnalysisRun]:
    payload = json.loads((output / "smoke.json").read_text())
    if not isinstance(payload, dict):
        raise ValueError("smoke report must be an object")
    details = cast(dict[str, object], payload)
    if details.get("frozen") is not True or details.get("status") != "passed":
        raise ValueError("smoke did not report a successful frozen execution")
    run = load_analysis_run(read_run_bytes(output / "analysis-run.json"))
    if details.get("result_fingerprint") != run.result_fingerprint:
        raise ValueError("smoke report differs from its saved analysis result")
    packages = details.get("packages")
    if (
        not isinstance(packages, dict)
        or packages.get("cryoopt") != run.engine.package_version
    ):
        raise ValueError("smoke package version differs from its saved analysis result")
    if (
        read_system_project(output / "saved-project.json")
        != run.input.source_project_snapshot
    ):
        raise ValueError("saved project differs from the recorded analysis input")
    return details, run


def verify_reopened(
    project: Path,
    expected_hash: str,
    previous: AnalysisRun,
    details: dict[str, object],
    current: AnalysisRun,
) -> None:
    if file_hash(project) != expected_hash:
        raise ValueError("previous saved project changed during replacement")
    if (
        details.get("existing_project_supplied") is not True
        or details.get("source_project_unchanged") is not True
        or details.get("input_project_path") != str(project)
        or details.get("opened_project_path") != str(project)
        or details.get("input_project_hash") != expected_hash
        or details.get("opened_project_hash") != expected_hash
    ):
        raise ValueError(
            "new application did not reopen the exact previous saved project"
        )
    if (
        current.input.source_project_snapshot != read_system_project(project)
        or current.input.input_fingerprint != previous.input.input_fingerprint
        or not scientific_results_match(previous, current)
    ):
        raise ValueError(
            "reopened project changed the recorded input or scientific result"
        )


def replacement_label(same_bundle: bool, previous: str, current: str) -> str:
    if same_bundle:
        return "same-build reinstall; not a version upgrade"
    if previous == current:
        return (
            f"different bundle replacement; same package version {current}; "
            "not a version upgrade"
        )
    return (
        f"different-version bundle replacement ({previous} -> {current}); "
        "no schema migration claimed"
    )


def reopened_report(
    same_bundle: bool, previous: AnalysisRun, current: AnalysisRun
) -> dict[str, object]:
    updated = [
        new.model_id
        for old, new in zip(
            previous.evidence_snapshot, current.evidence_snapshot, strict=True
        )
        if old.model_card.checksum != new.model_card.checksum
    ]
    return {
        "previous_project_reopened": True,
        "scientific_result_preserved": True,
        "previous_run_checksum": previous.checksum,
        "current_run_checksum": current.checksum,
        "previous_result_fingerprint": previous.result_fingerprint,
        "current_result_fingerprint": current.result_fingerprint,
        "previous_package_version": previous.engine.package_version,
        "current_package_version": current.engine.package_version,
        "updated_model_cards": updated,
        "scientific_result_diff": (
            "exact result fingerprint"
            if previous.engine.package_version == current.engine.package_version
            else "exact outputs and statuses with verified v1 model card updates"
            if updated
            else "exact saved-output projections; engine version excluded"
        ),
        "upgrade": replacement_label(
            same_bundle, previous.engine.package_version, current.engine.package_version
        ),
    }
