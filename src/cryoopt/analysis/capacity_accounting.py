"""Capacity-basis classification attached to component contributions."""

from collections.abc import Iterable

from cryoopt.contracts.capacity import AccountingClass as ContractAccountingClass
from cryoopt.contracts.contributions import CapacityAccountingEntry
from cryoopt.domain.system import ThermalNode


def capacity_accounting(
    owner_id: str, nodes: Iterable[ThermalNode]
) -> tuple[CapacityAccountingEntry, ...]:
    entries: list[CapacityAccountingEntry] = []
    for node in nodes:
        selection = node.capacity
        if selection is None:
            continue
        accounting = dict(selection.contribution_accounting).get(owner_id)
        if accounting is not None:
            entries.append(
                CapacityAccountingEntry(
                    stage_id=node.node_id,
                    accounting_class=ContractAccountingClass(accounting.value),
                )
            )
    return tuple(entries)
