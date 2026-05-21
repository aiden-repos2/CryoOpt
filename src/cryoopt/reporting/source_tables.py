"""Copy scalar source fields into auditable report tables without calculations."""

from collections.abc import Iterable, Mapping, Sequence
from typing import cast

from cryoopt.reporting.privacy import private_path
from cryoopt.visualization.view_types import (
    DisplayCell,
    SourceRef,
    TableColumn,
    ViewRow,
    ViewScalar,
    ViewSpec,
)


def scalar_fields(value: object, path: str = "") -> Iterable[tuple[str, ViewScalar]]:
    if private_path(path):
        return
    if isinstance(value, Mapping):
        for key, child in value.items():
            segment = str(key).replace("~", "~0").replace("/", "~1")
            yield from scalar_fields(child, f"{path}/{segment}")
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for index, child in enumerate(value):
            yield from scalar_fields(child, f"{path}/{index}")
    elif value is None or type(value) in (str, int, float, bool):
        yield path, cast(ViewScalar, value)


def field_table(
    table_id: str,
    title: str,
    checksum: str,
    fields: Iterable[tuple[str, ViewScalar]],
    *,
    fingerprint: str | None = None,
) -> ViewSpec:
    rows = []
    values = dict(fields)
    for index, (path, value) in enumerate(values.items()):
        suffix = path.rsplit("/", 1)[-1]
        unit = next(
            (
                u
                for ending, u in (
                    ("_w", "W"),
                    ("_kg", "kg"),
                    ("_s", "s"),
                    ("_db", "dB"),
                )
                if suffix.endswith(ending)
            ),
            None,
        )
        if suffix == "value":
            authored_unit = values.get(path.rsplit("/", 1)[0] + "/unit")
            if isinstance(authored_unit, str):
                unit = authored_unit
        if suffix in {"source_value", "absolute_delta"} and "/metrics/" in path:
            metric_unit = values.get(path.split("/cells/", 1)[0] + "/unit")
            if isinstance(metric_unit, str):
                unit = metric_unit
        if suffix in {
            "relative_delta",
            "utilization",
            "reserve_fraction",
            "reserve_threshold",
        }:
            unit = "1"
        text = "Unavailable / not supplied" if value is None else str(value)
        cell = DisplayCell(
            cell_id=f"{table_id}:r{index + 1}",
            source=SourceRef(checksum, path),
            raw_value=value,
            unit=unit,
            display_value=value,
            display_unit=unit,
            display_text=text,
            statuses=(),
            diagnostic_codes=(),
        )
        rows.append(ViewRow(row_id=path, cells=(cell,)))
    return ViewSpec(
        view_id=table_id,
        kind="table",
        title=title,
        source_checksum=checksum,
        source_result_fingerprint=fingerprint,
        columns=(TableColumn("value", "Source value"),),
        rows=tuple(rows),
        statuses=(),
        notices=(),
    )


def named_fields(
    document: Mapping[str, object], names: tuple[str, ...]
) -> Iterable[tuple[str, ViewScalar]]:
    for name in names:
        yield from scalar_fields(document[name], "/" + name)
