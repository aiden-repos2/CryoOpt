"""Collect explicit per-stage baseline assignments without guessing a load's role."""

from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cryoopt.application.wiring_records import objects, resolve_capacity
from cryoopt.contracts.capacity import AccountingClass, CapacityBasis
from cryoopt.io.measurement_csv import ImportPreview, scenario


@dataclass(frozen=True, slots=True)
class BaselineQuestion:
    stage_id: str
    owner_id: str
    baseline_id: str


def _owners(system: dict[str, Any]) -> dict[str, set[str]]:
    owners: dict[str, set[str]] = {}

    def record(stage: object, owner: object) -> None:
        if isinstance(stage, str) and stage and isinstance(owner, str) and owner:
            owners.setdefault(stage, set()).add(owner)

    for source in objects(system.get("heat_sources")):
        record(source.get("receiving_stage_id"), source.get("source_id"))
        for share in objects(source.get("deposition")):
            record(share.get("stage_id"), source.get("source_id"))
    for path in objects(system.get("thermal_paths")):
        for endpoint in ("node_a", "node_b"):
            record(path.get(endpoint), path.get("path_id"))
    for cable in objects(system.get("cable_assemblies")):
        for anchor in objects(cable.get("anchors")):
            record(anchor.get("node_id"), cable.get("cable_id"))
    return owners


def baseline_questions(
    preview: ImportPreview,
    project_path: str | Path | None = None,
    *,
    before: dict[str, Any] | None = None,
) -> tuple[BaselineQuestion, ...]:
    """Ask for every missing classification at stages with new contributions."""
    draft = preview.draft
    system = scenario(draft, preview.scenario_id).get("system")
    if not isinstance(system, dict):
        raise ValueError("Define a scenario system first.")
    owners = _owners(system)
    previous = (
        _owners(scenario(before, preview.scenario_id).get("system") or {})
        if before is not None
        else {}
    )
    counts = Counter(
        node["node_id"]
        for node in objects(system.get("nodes"))
        if isinstance(node.get("node_id"), str)
    )
    questions = []
    for node in objects(system.get("nodes")):
        stage, capacity = node.get("node_id"), node.get("capacity")
        if not isinstance(stage, str) or not isinstance(capacity, dict):
            continue
        if not owners.get(stage, set()) - previous.get(stage, set()):
            continue
        record = capacity.get("record")
        if not isinstance(record, dict):
            continue
        basis, baseline = (
            record.get("capacity_basis"),
            record.get("baseline_configuration_id"),
        )
        if record.get("source_kind") == "catalog":
            resolved = resolve_capacity(draft, record, project_path)
            basis, baseline = (
                resolved.capacity_basis,
                resolved.baseline_configuration_id,
            )
        if basis != CapacityBasis.INCREMENTAL_EXTERNAL_LOAD:
            continue
        if counts[stage] != 1:
            raise ValueError(
                f"Use a unique ID for stage '{stage}' before classifying loads."
            )
        assigned = capacity.get("contribution_accounting", {})
        if not isinstance(assigned, dict):
            raise ValueError(f"Repair contribution accounting on {stage}.")
        for owner in sorted(owners[stage]):
            if (
                before is not None and owner not in previous.get(stage, set())
            ) or assigned.get(owner) not in tuple(AccountingClass):
                questions.append(
                    BaselineQuestion(stage, owner, str(baseline or "unspecified"))
                )
    return tuple(questions)


def classify_loads(
    preview: ImportPreview,
    questions: tuple[BaselineQuestion, ...],
    answers: dict[BaselineQuestion, AccountingClass],
) -> ImportPreview:
    if set(questions) != set(answers):
        raise ValueError("Classify every listed load before applying the edit.")
    draft = deepcopy(preview.draft)
    system = scenario(draft, preview.scenario_id)["system"]
    nodes = {
        node.get("node_id"): node
        for node in objects(system.get("nodes"))
        if isinstance(node.get("node_id"), str)
    }
    for item in questions:
        capacity = nodes[item.stage_id]["capacity"]
        assignments = capacity.setdefault("contribution_accounting", {})
        assignments[item.owner_id] = AccountingClass(answers[item]).value
    return ImportPreview(draft, preview.scenario_id, preview.summary)
