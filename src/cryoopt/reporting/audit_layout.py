"""Lossless grouping of repeated report-source bindings for the PDF appendix."""

from collections import Counter
from dataclasses import dataclass

from cryoopt.reporting.document import ReportDocument
from cryoopt.visualization.view_types import SourceRef


@dataclass(frozen=True, slots=True)
class CompactIdentifiers:
    prefix: str
    alternatives: tuple[str, ...]
    suffix: str

    def expand(self) -> tuple[str, ...]:
        return tuple(self.prefix + value + self.suffix for value in self.alternatives)

    def text(self) -> str:
        if len(self.alternatives) == 1:
            return self.expand()[0]
        return self.prefix + "{" + " | ".join(self.alternatives) + "}" + self.suffix


def _shared_prefix(values: tuple[str, ...]) -> str:
    if not values:
        return ""
    first, last = min(values), max(values)
    for index, (left, right) in enumerate(zip(first, last, strict=False)):
        if left != right:
            return first[:index]
    return first


def compact_identifiers(values: tuple[str, ...]) -> CompactIdentifiers:
    prefix = _shared_prefix(values)
    tails = tuple(value[len(prefix) :] for value in values)
    suffix = _shared_prefix(tuple(value[::-1] for value in tails))[::-1]
    ends = -len(suffix) if suffix else None
    return CompactIdentifiers(prefix, tuple(value[:ends] for value in tails), suffix)


def _item_prefix(value: str) -> str:
    length = 5 if value.startswith("diff:") else 3 if value.startswith("run:") else 2
    return ":".join(value.split(":")[:length])


@dataclass(frozen=True, slots=True)
class AuditLayout:
    path_prefixes: tuple[tuple[str, str], ...]
    item_prefixes: tuple[tuple[str, str], ...]
    rows: tuple[tuple[SourceRef, tuple[CompactIdentifiers, ...]], ...]


def audit_layout(document: ReportDocument) -> AuditLayout:
    paths = Counter(item.source.path.rpartition("/")[0] for item in document.audit)
    items = Counter(_item_prefix(item.item_id) for item in document.audit)
    path_aliases = {
        prefix: f"P{index + 1}"
        for index, prefix in enumerate(
            prefix for prefix, count in paths.items() if prefix and count >= 3
        )
    }
    item_aliases = {
        prefix: f"I{index + 1}"
        for index, prefix in enumerate(
            prefix for prefix, count in items.items() if prefix and count >= 3
        )
    }
    groups: dict[SourceRef, dict[str, list[str]]] = {}
    for item in document.audit:
        prefix = _item_prefix(item.item_id)
        alias = item_aliases.get(prefix, prefix)
        value = alias + item.item_id[len(prefix) :]
        groups.setdefault(item.source, {}).setdefault(alias, []).append(value)
    rows = tuple(
        (
            source,
            tuple(
                compact_identifiers(tuple(dict.fromkeys(values)))
                for values in by_prefix.values()
            ),
        )
        for source, by_prefix in groups.items()
    )
    return AuditLayout(tuple(path_aliases.items()), tuple(item_aliases.items()), rows)
