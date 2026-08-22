"""Write saved study values and their availability to CSV."""

import json
from collections.abc import Iterable, Mapping

from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.io.csv_encoding import CsvFile, encode_csv

_MONEY_FIELDS = frozenset(
    {
        "capital_total",
        "annual_electricity",
        "annual_maintenance",
        "annual_helium",
        "annual_operating_total",
        "ownership_total",
    }
)


def study_csv_file(run: AnalysisRunV2) -> CsvFile:
    """Copy scalar result fields, retaining source pointers and nulls."""
    results = run.study_results.model_dump(mode="json", exclude_none=False)
    rows = []
    for package, value in sorted(results.items()):
        if value is None:
            continue
        state = (
            value.get("outcome", {}).get("state", "recorded")
            if isinstance(value, dict)
            else "recorded"
        )
        for path, scalar in _scalar_paths(value, f"/study_results/{package}"):
            rows.append(
                (
                    run.run_id,
                    package,
                    path,
                    "missing" if scalar is None else "available",
                    str(state),
                    _value_text(scalar),
                    _unit(run, package, path),
                )
            )
    columns = (
        "run_id",
        "study",
        "source_path",
        "value_status",
        "study_state",
        "value",
        "unit",
    )
    return CsvFile("study_results.csv", encode_csv(columns, tuple(rows)))


def _scalar_paths(value: object, path: str) -> Iterable[tuple[str, object]]:
    if isinstance(value, Mapping):
        for key, child in sorted(value.items()):
            escaped = str(key).replace("~", "~0").replace("/", "~1")
            yield from _scalar_paths(child, f"{path}/{escaped}")
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            yield from _scalar_paths(child, f"{path}/{index}")
    else:
        yield path, value


def _value_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _unit(run: AnalysisRunV2, package: str, path: str) -> str:
    suffix = path.rsplit("/", 1)[-1]
    if package == "cost" and suffix in _MONEY_FIELDS:
        cost = run.study_results.cost
        return cost.currency if cost is not None else ""
    if package == "fit" and "/coefficients/" in path:
        tokens = path.split("/")
        fit = run.study_results.fit
        if fit is not None:
            return fit.candidates[int(tokens[4])].coefficient_units.get(suffix, "")
    for ending, unit in (
        ("_mol_s", "mol/s"),
        ("_k", "K"),
        ("_w", "W"),
        ("_kg", "kg"),
        ("_s", "s"),
    ):
        if suffix.endswith(ending):
            return unit
    return ""


__all__ = ["study_csv_file"]
