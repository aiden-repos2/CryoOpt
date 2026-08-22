"""Scenario and component navigation projected from authored draft values."""

from dataclasses import dataclass

from cryoopt.gui.editors.draft_values import Draft, DraftPath, display_value
from cryoopt.json_types import JsonValue


@dataclass(frozen=True)
class NavigationEntry:
    label: str
    path: DraftPath
    children: tuple["NavigationEntry", ...] = ()


def navigation_entries(document: Draft) -> tuple[NavigationEntry, ...]:
    entries = [NavigationEntry("Project", ())]
    for key, label in (
        ("metadata", "Project information"),
        ("scenarios", "Scenarios"),
        ("catalog_manifests", "Catalog references"),
        ("response_datasets", "Response datasets"),
        ("model_policy", "Model policy"),
        ("migration_history", "Migration history"),
        ("display_preferences", "Display preferences"),
        ("extensions", "Extensions"),
    ):
        if key not in document:
            continue
        children = (
            _scenarios(document[key])
            if key == "scenarios"
            else _owners(document[key], (key,))
            if key == "response_datasets"
            else ()
        )
        entries.append(NavigationEntry(label, (key,), children))
    return tuple(entries)


def _scenarios(value: JsonValue) -> tuple[NavigationEntry, ...]:
    if not isinstance(value, list):
        return ()
    entries = []
    for index, scenario in enumerate(value):
        path: DraftPath = ("scenarios", index)
        children = []
        if isinstance(scenario, dict):
            system = scenario.get("system")
            if isinstance(system, dict):
                for key, label in (
                    ("nodes", "Stages and reservoirs"),
                    ("thermal_paths", "Thermal paths"),
                    ("cable_assemblies", "Cables"),
                    ("heat_sources", "Heat sources"),
                ):
                    if key in system:
                        group_path = (*path, "system", key)
                        children.append(
                            NavigationEntry(
                                label, group_path, _owners(system[key], group_path)
                            )
                        )
            for key, label in (
                ("analysis_settings", "Analysis settings"),
                ("assumption_notes", "Assumptions"),
                ("operating_case", "Operating case"),
            ):
                if key in scenario:
                    children.append(NavigationEntry(label, (*path, key)))
            study = scenario.get("study")
            if isinstance(study, dict):
                study_path = (*path, "study")
                children.append(
                    NavigationEntry(
                        "Studies",
                        study_path,
                        tuple(
                            NavigationEntry(
                                key.replace("_", " ").title(), (*study_path, key)
                            )
                            for key in (
                                "device",
                                "fit",
                                "circulation",
                                "envelope",
                                "cost",
                            )
                            if key in study and study[key] is not None
                        ),
                    )
                )
        entries.append(NavigationEntry(display_value(scenario), path, tuple(children)))
    return tuple(entries)


def _owners(value: JsonValue, path: DraftPath) -> tuple[NavigationEntry, ...]:
    if not isinstance(value, list):
        return ()
    entries = []
    for index, owner in enumerate(value):
        label = display_value(owner)
        if isinstance(owner, dict):
            identity = next(
                (
                    owner[key]
                    for key in (
                        "node_id",
                        "path_id",
                        "cable_id",
                        "source_id",
                        "dataset_id",
                    )
                    if key in owner
                ),
                index + 1,
            )
            kind = owner.get("kind") or owner.get("role")
            label = f"{identity}" + (
                f" · {str(kind).replace('_', ' ')}" if kind else ""
            )
        entries.append(NavigationEntry(label, (*path, index)))
    return tuple(entries)
