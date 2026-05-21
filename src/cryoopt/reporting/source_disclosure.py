"""Identify which user inputs can be included in a report."""

from collections.abc import Iterable, Mapping, Sequence

from cryoopt.contracts.run import AnalysisRun

_RESTRICTED = {"metadata_only", "permission_required", "prohibited"}


def _restricted_paths(value: object, path: str) -> Iterable[str]:
    if isinstance(value, Mapping):
        if value.get("source_kind") == "catalog":
            yield path
            return
        provenance = value.get("provenance")
        license_record = (
            provenance.get("license") if isinstance(provenance, Mapping) else None
        )
        if (
            isinstance(license_record, Mapping)
            and license_record.get("redistribution") in _RESTRICTED
        ):
            yield path
            return
        for key, child in value.items():
            segment = str(key).replace("~", "~0").replace("/", "~1")
            if key != "extensions":
                yield from _restricted_paths(child, f"{path}/{segment}")
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for index, child in enumerate(value):
            yield from _restricted_paths(child, f"{path}/{index}")


def restricted_record_paths(run: AnalysisRun) -> tuple[str, ...]:
    original = next(
        scenario
        for scenario in run.input.source_project_snapshot.scenarios
        if scenario.scenario_id == run.input.scenario_id
    )
    return tuple(
        _restricted_paths(
            original.model_dump(mode="json", exclude_none=False),
            "/input/calculation_scenario_snapshot",
        )
    ) + tuple(
        f"/catalog_snapshot/{index}/record_snapshot"
        for index in range(len(run.catalog_snapshot))
    )


def inside_record(path: str, prefixes: tuple[str, ...]) -> bool:
    return any(path == prefix or path.startswith(prefix + "/") for prefix in prefixes)
