"""Pure input and output records for measured temperature-response fits."""

from dataclasses import dataclass
from typing import Literal

type PointRole = Literal["calibration", "holdout"]
type PlateFamily = Literal["isolated_50", "isolated_4", "additive", "bilinear"]
type MxcFamily = Literal["affine", "square_root"]


@dataclass(frozen=True, slots=True)
class ResponseContext:
    dataset_id: str
    dataset_version: str
    installation_id: str
    operating_configuration_id: str
    operating_state_id: str
    target_stage_id: str
    load_reference: str
    load_zero_reference: str
    held_constant_conditions: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PlateDomain:
    q50_min_w: float
    q50_max_w: float
    q4_min_w: float
    q4_max_w: float


@dataclass(frozen=True, slots=True)
class MxcDomain:
    power_min_w: float
    power_max_w: float


@dataclass(frozen=True, slots=True)
class PlateObservation:
    point_id: str
    q50_w: float
    q4_w: float
    temperature_k: float
    role: PointRole


@dataclass(frozen=True, slots=True)
class MxcObservation:
    point_id: str
    heater_power_w: float
    temperature_k: float
    role: PointRole


@dataclass(frozen=True, slots=True)
class FittedCoefficient:
    name: str
    value: float
    unit: str


@dataclass(frozen=True, slots=True)
class PointPrediction:
    point_id: str
    role: PointRole
    observed_k: float
    predicted_k: float
    residual_k: float  # Observed minus predicted.


@dataclass(frozen=True, slots=True)
class ErrorScores:
    mae_k: float
    rmse_k: float
    max_error_k: float


@dataclass(frozen=True, slots=True)
class ResponseFit:
    family: PlateFamily | MxcFamily
    context: ResponseContext
    domain: PlateDomain | MxcDomain
    coefficients: tuple[FittedCoefficient, ...]
    calibration_ids: tuple[str, ...]
    holdout_ids: tuple[str, ...]
    predictions: tuple[PointPrediction, ...]
    calibration_scores: ErrorScores
    holdout_scores: ErrorScores | None
