"""Write the model and catalog settings for each scenario to CSV."""

import json
from collections.abc import Sequence

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.diff import ScenarioDiff
from cryoopt.io.csv_encoding import CsvFile, encode_csv


def diff_bases_csv(diff: ScenarioDiff) -> CsvFile:
    columns = (
        "comparison_id",
        "basis_index",
        "scenario_id",
        "is_baseline",
        "outcome_type",
        "project_id",
        "source_artifact_hash",
        "project_fingerprint",
        "project_fingerprint_policy",
        "package_version",
        "build_id",
        "model_versions_json",
        "catalog_manifests_json",
        "numerical_policy_id",
        "numerical_policy_version",
        "physical_constants_version",
    )
    rows = tuple(
        (
            diff.diff_id,
            str(index),
            outcome.scenario_id,
            str(outcome.scenario_id == diff.baseline_scenario_id).lower(),
            outcome.outcome_type,
            outcome.basis.project_id,
            outcome.basis.source_checksum,
            outcome.basis.project_fingerprint,
            outcome.basis.fingerprint_policy,
            outcome.basis.engine.package_version,
            outcome.basis.engine.build_id or "",
            _contracts(outcome.basis.model_versions),
            _contracts(outcome.basis.catalog_manifests),
            outcome.basis.numerical_policy_id,
            str(outcome.basis.numerical_policy_version),
            outcome.basis.physical_constants_version,
        )
        for index, outcome in enumerate(diff.scenario_outcomes, start=1)
    )
    return CsvFile("comparison_bases.csv", encode_csv(columns, rows))


def _contracts(values: Sequence[FrozenContract]) -> str:
    payload = [item.model_dump(mode="json", exclude_none=True) for item in values]
    return json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )


__all__ = ["diff_bases_csv"]
