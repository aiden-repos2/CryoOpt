"""Check that the installed wheels agree across CI jobs."""

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from itertools import combinations
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tools.matrix_evidence_cells import (
        DEFAULT_CELLS,
        WINDOWS_POLICY_LIMITATION,
        CellEvidence,
        canonical_cell_id,
        cell_summary,
        expected_cells,
        load_cells,
        verify_cell,
    )
    from tools.matrix_evidence_io import JsonObject, MatrixEvidenceError, sha256
else:
    from matrix_evidence_cells import (
        DEFAULT_CELLS,
        WINDOWS_POLICY_LIMITATION,
        CellEvidence,
        canonical_cell_id,
        cell_summary,
        expected_cells,
        load_cells,
        verify_cell,
    )
    from matrix_evidence_io import JsonObject, MatrixEvidenceError, sha256

from cryoopt.application.reproduce_runs import (
    ReproducibilityContext,
    compare_run_objects,
)
from cryoopt.contracts.reproducibility import (
    ReproducibilityStatus,
    ReproducibilityTolerancePolicy,
    ToleranceRule,
)
from cryoopt.io.reproducibility_json import write_reproducibility_report

INCOMPLETE_PLATFORM_LIMITATION = (
    "evidence does not contain both Python versions for Ubuntu 24.04 on one "
    "declared architecture and one macOS 14+ arm64 release"
)


def _policy() -> ReproducibilityTolerancePolicy:
    def rule(absolute: float) -> ToleranceRule:
        return ToleranceRule(absolute_tolerance=absolute, relative_tolerance=1e-9)

    return ReproducibilityTolerancePolicy(
        policy_id="cross-platform-v1",
        policy_version=1,
        power=rule(1e-12),
        mass=rule(1e-6),
        duration=rule(1e-12),
        attenuation=rule(1e-6),
        dimensionless=rule(1e-12),
    )


def _compare_runs(
    cells: Sequence[CellEvidence],
    reports_directory: Path,
    policy: ReproducibilityTolerancePolicy,
    *,
    benchmark: bool = False,
) -> list[JsonObject]:
    created_at = datetime.now(UTC)
    prefix = "benchmark-" if benchmark else ""
    diffs: list[JsonObject] = []
    for index, (baseline, candidate) in enumerate(combinations(cells, 2), start=1):
        report = compare_run_objects(
            baseline.benchmark_run if benchmark else baseline.run,
            candidate.benchmark_run if benchmark else candidate.run,
            tolerance_policy=policy,
            context=ReproducibilityContext(
                report_id=f"matrix-{prefix}pair-{index:02d}",
                created_at_utc=created_at,
            ),
        )
        if report.status not in {
            ReproducibilityStatus.EXACT,
            ReproducibilityStatus.WITHIN_TOLERANCE,
        }:
            raise MatrixEvidenceError(
                f"{prefix}{baseline.cell_id} and {candidate.cell_id} "
                f"are {report.status.value}"
            )
        filename = f"{prefix}{baseline.cell_id}--{candidate.cell_id}.json"
        write_reproducibility_report(reports_directory / filename, report)
        diffs.append(
            {
                "checksum": report.checksum,
                "baseline_cell_id": baseline.cell_id,
                "candidate_cell_id": candidate.cell_id,
                "report": filename,
                "status": report.status.value,
            }
        )
    return diffs


def aggregate(
    evidence_root: Path,
    reports_directory: Path,
    requested_cells: Sequence[str],
    expected_source_revision: str,
    expected_benchmark_project: Path,
) -> JsonObject:
    expected = expected_cells(requested_cells)
    cells = load_cells(evidence_root)
    expected_by_identity = {canonical_cell_id(item): item for item in expected}
    cells_by_identity = {canonical_cell_id(item): cell for item, cell in cells.items()}
    if set(cells_by_identity) != set(expected_by_identity):
        missing = sorted(
            expected_by_identity[item]
            for item in set(expected_by_identity) - set(cells_by_identity)
        )
        unexpected = sorted(
            cells_by_identity[item].cell_id
            for item in set(cells_by_identity) - set(expected_by_identity)
        )
        raise MatrixEvidenceError(
            f"matrix cells differ; missing={missing}, unexpected={unexpected}"
        )
    ordered = tuple(cells_by_identity[canonical_cell_id(item)] for item in expected)
    source_revisions = {
        verify_cell(cell, expected_benchmark_project) for cell in ordered
    }
    if len(source_revisions) != 1:
        raise MatrixEvidenceError("matrix cells do not share one source revision")
    source_revision = next(iter(source_revisions))
    if source_revision != expected_source_revision:
        raise MatrixEvidenceError("matrix source revision differs from checkout")
    benchmark_identities = {
        (
            cell.benchmark["project_sha256"],
            cell.benchmark["project_fingerprint"],
            cell.benchmark["scenario_fingerprint"],
        )
        for cell in ordered
    }
    if len(benchmark_identities) != 1:
        raise MatrixEvidenceError("matrix benchmark input identities differ")
    if reports_directory.exists():
        raise MatrixEvidenceError("reproducibility report directory already exists")
    reports_directory.mkdir(parents=True)
    policy = _policy()
    diffs = _compare_runs(ordered, reports_directory, policy)
    benchmark_diffs = _compare_runs(ordered, reports_directory, policy, benchmark=True)
    limitations = []
    if any(item.startswith("windows-2025-") for item in expected):
        limitations.append(WINDOWS_POLICY_LIMITATION)
    qualifies = platform_matrix_qualifies(expected)
    if not qualifies:
        limitations.append(INCOMPLETE_PLATFORM_LIMITATION)
    return {
        "matrix_evidence_schema_version": 1,
        "status": "passed_with_policy_limitation" if limitations else "passed",
        "release_status": "blocked" if limitations else "not_determined",
        "platform_matrix_qualifies": qualifies,
        "platform_policy": "ubuntu24-macos-arm64-v1",
        "deferred_platforms": ["Windows 11 x86_64"],
        "source_revision": source_revision,
        "benchmark_project_sha256": sha256(expected_benchmark_project),
        "expected_cells": list(expected),
        "cells": [cell_summary(item) for item in ordered],
        "reproducibility": diffs,
        "benchmark_reproducibility": benchmark_diffs,
        "tolerance_policy": policy.model_dump(mode="json"),
        "platform_policy_limitations": limitations,
    }


def platform_matrix_qualifies(cells: Sequence[str]) -> bool:
    by_runner: dict[str, set[str]] = {}
    identities: set[str] = set()
    for cell_id in cells:
        try:
            identity = canonical_cell_id(cell_id)
        except MatrixEvidenceError:
            return False
        if identity in identities:
            return False
        identities.add(identity)
        runner, _, python_version = identity.rpartition("-py")
        by_runner.setdefault(runner, set()).add(python_version)
    required_versions = {"3.12", "3.13"}
    macos = any(
        runner.startswith("macos-")
        and runner.removeprefix("macos-").isdigit()
        and int(runner.removeprefix("macos-")) >= 14
        and versions == required_versions
        for runner, versions in by_runner.items()
    )
    ubuntu = any(
        by_runner.get(runner) == required_versions
        for runner in ("ubuntu-24.04", "ubuntu-24.04-arm64")
    )
    return macos and ubuntu


def _write_summary(path: Path, payload: JsonObject) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reports-directory", type=Path, required=True)
    parser.add_argument("--expected-source-revision", required=True)
    parser.add_argument("--expected-benchmark-project", type=Path, required=True)
    parser.add_argument("--expected-cell", action="append", dest="expected_cells")
    arguments = parser.parse_args(argv)
    expected = arguments.expected_cells or list(DEFAULT_CELLS)
    try:
        summary = aggregate(
            arguments.evidence_root,
            arguments.reports_directory,
            expected,
            arguments.expected_source_revision,
            arguments.expected_benchmark_project,
        )
    except Exception as exc:  # CI retains a machine-readable failure boundary.
        _write_summary(
            arguments.output,
            {
                "matrix_evidence_schema_version": 1,
                "status": "failed",
                "error": type(exc).__name__,
                "message": str(exc),
            },
        )
        print(str(exc), file=sys.stderr)
        return 1
    _write_summary(arguments.output, summary)
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
