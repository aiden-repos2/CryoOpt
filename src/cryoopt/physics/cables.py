"""Segmented cable conduction and optional assembly trade metrics."""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import pairwise
from typing import Literal

from cryoopt.constants import SPEED_OF_LIGHT_M_S
from cryoopt.domain.cables import CableAnchor, CableAssembly
from cryoopt.physics.conduction import conductive_heat_w
from cryoopt.physics.electrical import RfPowerMetrics, rf_power_metrics
from cryoopt.physics.errors import ModelInputError


@dataclass(frozen=True, slots=True)
class CableSegmentResult:
    segment_index: int
    warm_node_id: str
    cold_node_id: str
    length_m: float
    heat_current_w: float


@dataclass(frozen=True, slots=True)
class CableEvaluation:
    cable_id: str
    segments: tuple[CableSegmentResult, ...]
    mass_kg: float | None
    delay_s: float | None
    attenuation_db: float | None
    attenuation_basis: Literal["reference_condition_estimate"] | None
    rf_power: RfPowerMetrics | None
    diagnostic_codes: tuple[str, ...]


def evaluate_cable(
    cable: CableAssembly, node_temperatures_k: Mapping[str, float]
) -> CableEvaluation:
    """Evaluate one cable assembly without assigning stage-ledger signs."""
    _validate_topology(cable, node_temperatures_k)
    segments = tuple(
        _evaluate_segment(cable, index, left, right, node_temperatures_k)
        for index, (left, right) in enumerate(pairwise(cable.anchors), start=1)
    )
    total_length_m = cable.anchors[-1].path_position_m - (
        cable.anchors[0].path_position_m
    )
    missing: list[str] = []
    mass_kg = _mass_kg(cable, total_length_m)
    if mass_kg is None:
        missing.append("CBL_OPTIONAL_MASS_UNAVAILABLE")
    speed_m_s = _propagation_speed_m_s(cable)
    delay_s = total_length_m / speed_m_s if speed_m_s is not None else None
    if delay_s is not None and not math.isfinite(delay_s):
        delay_s = None
    if delay_s is None:
        missing.append("CBL_OPTIONAL_DELAY_UNAVAILABLE")
    attenuation_db, attenuation_issue = _attenuation_db(cable, total_length_m)
    if attenuation_issue is not None:
        missing.append(attenuation_issue)
    rf_power = _rf_trade(cable, attenuation_db)
    return CableEvaluation(
        cable_id=cable.cable_id,
        segments=segments,
        mass_kg=mass_kg,
        delay_s=delay_s,
        attenuation_db=attenuation_db,
        attenuation_basis=(
            "reference_condition_estimate" if attenuation_db is not None else None
        ),
        rf_power=rf_power,
        diagnostic_codes=tuple(missing),
    )


def _evaluate_segment(
    cable: CableAssembly,
    index: int,
    warm: CableAnchor,
    cold: CableAnchor,
    temperatures: Mapping[str, float],
) -> CableSegmentResult:
    length_m = cold.path_position_m - warm.path_position_m
    heat_parts = (
        conductive_heat_w(
            temperatures[warm.node_id],
            temperatures[cold.node_id],
            length_m,
            constituent.cross_section_m2,
            cable.count * constituent.multiplicity,
            constituent.material.curve,
        )
        for constituent in cable.construction.constituents
    )
    try:
        heat_w = math.fsum(heat_parts)
    except (OverflowError, ValueError) as error:
        if isinstance(error, ModelInputError):
            raise
        raise ModelInputError(
            "CBL_NONFINITE_RESULT",
            "cable segment heat exceeds the finite numerical domain",
            context={"operation": "cable_segment_conduction", "segment_index": index},
        ) from error
    if not math.isfinite(heat_w):
        raise ModelInputError(
            "CBL_NONFINITE_RESULT", "cable segment heat is not finite",
            context={"operation": "cable_segment_conduction", "segment_index": index},
        )
    return CableSegmentResult(
        segment_index=index,
        warm_node_id=warm.node_id,
        cold_node_id=cold.node_id,
        length_m=length_m,
        heat_current_w=heat_w,
    )


def _mass_kg(cable: CableAssembly, length_m: float) -> float | None:
    parts: list[float] = []
    for item in cable.construction.constituents:
        density = item.density_kg_m3
        if density is None or not math.isfinite(density) or density <= 0.0:
            return None
        parts.append(
            cable.count
            * item.multiplicity
            * item.cross_section_m2
            * length_m
            * density
        )
    try:
        mass_kg = math.fsum(parts)
    except (OverflowError, ValueError):
        return None
    return mass_kg if math.isfinite(mass_kg) and mass_kg >= 0.0 else None


def _propagation_speed_m_s(cable: CableAssembly) -> float | None:
    record = cable.construction
    if record.phase_velocity_m_s is not None and record.velocity_factor is not None:
        return None
    if record.phase_velocity_m_s is not None:
        speed_m_s = record.phase_velocity_m_s
        return speed_m_s if math.isfinite(speed_m_s) and speed_m_s > 0.0 else None
    if (
        record.velocity_factor is not None
        and math.isfinite(record.velocity_factor)
        and 0.0 < record.velocity_factor <= 1.0
    ):
        return record.velocity_factor * SPEED_OF_LIGHT_M_S
    return None


def _rf_trade(
    cable: CableAssembly, attenuation_db: float | None
) -> RfPowerMetrics | None:
    trade = cable.rf_trade_case
    if trade is None or trade.input_power_w is None or attenuation_db is None:
        return None
    return rf_power_metrics(attenuation_db, trade.input_power_w)


def _attenuation_db(
    cable: CableAssembly, length_m: float
) -> tuple[float | None, str | None]:
    selection = cable.electrical_metric
    if selection is None:
        return None, None
    record = cable.construction
    if (
        record.attenuation_db_m is None
        or not math.isfinite(record.attenuation_db_m)
        or record.attenuation_db_m < 0.0
        or record.attenuation_reference_frequency_hz is None
        or record.attenuation_reference_temperature_k is None
    ):
        return None, "CBL_OPTIONAL_ATTENUATION_UNAVAILABLE"
    if (
        selection.frequency_hz != record.attenuation_reference_frequency_hz
        or selection.reference_temperature_k
        != record.attenuation_reference_temperature_k
    ):
        return None, "CBL_PRODUCT_DATA_MISMATCH"
    attenuation_db = record.attenuation_db_m * length_m
    if not math.isfinite(attenuation_db):
        return None, "CBL_OPTIONAL_ATTENUATION_UNAVAILABLE"
    return attenuation_db, None


def _validate_topology(
    cable: CableAssembly, temperatures: Mapping[str, float]
) -> None:
    if cable.count <= 0 or len(cable.anchors) < 2:
        raise ModelInputError(
            "CBL_COUNT_INVALID",
            "cable topology is incomplete",
            context={
                "supplied_count": cable.count,
                "anchor_count": len(cable.anchors),
                "required_anchor_minimum": 2,
            },
        )
    try:
        values = tuple(temperatures[anchor.node_id] for anchor in cable.anchors)
    except KeyError as exc:
        raise ModelInputError(
            "CBL_ANCHOR_UNKNOWN",
            f"unknown cable anchor: {exc.args[0]}",
            context={"unknown_node_id": str(exc.args[0])},
        ) from exc
    positions = tuple(anchor.path_position_m for anchor in cable.anchors)
    if any(right <= left for left, right in pairwise(positions)) or any(
        right >= left for left, right in pairwise(values)
    ):
        raise ModelInputError(
            "CBL_ANCHOR_ORDER_INVALID",
            "positions must increase while temperatures decrease",
            context={"anchor_count": len(cable.anchors)},
        )
