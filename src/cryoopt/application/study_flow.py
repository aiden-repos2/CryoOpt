"""Evaluate frozen-load circulation at a supplied mixing-chamber temperature."""

import math
from typing import Literal

from cryoopt.contracts.material_records import TemperatureDomain
from cryoopt.contracts.study_flow import CirculationRequest
from cryoopt.contracts.study_results import CirculationStudyResult, PackageOutcome
from cryoopt.physics.circulation import (
    CirculationApplicability,
    reference_flow_crossing_k,
    required_circulation_mol_s,
    required_reduced_circulation_mol_s,
)
from cryoopt.physics.errors import ModelInputError

CrossingStatus = Literal[
    "not_requested",
    "available",
    "screening_only",
    "zero_load",
    "out_of_domain",
    "unavailable",
    "failed",
]


def evaluate_circulation_study(
    request: CirculationRequest,
    *,
    mxc_temperature_k: float | None,
    selected_stage_heat_w: float | None,
) -> CirculationStudyResult:
    """Use physical heat and keep available flow distinct from reference flow."""
    heat_w = selected_heat_load_w(request, selected_stage_heat_w)
    limit_mol_s = (
        request.available_flow_limit.to_si("mol/s")
        if request.available_flow_limit is not None
        else None
    )
    if heat_w is None or mxc_temperature_k is None:
        missing = "physical stage heat" if heat_w is None else "MXC temperature"
        return _result(
            request,
            PackageOutcome(state="unavailable", reason=f"missing {missing}"),
            available_flow=limit_mol_s,
            reference_flow=(
                request.reference_flow.to_si("mol/s")
                if request.reference_flow is not None
                else None
            ),
            crossing_status=(
                "unavailable" if request.reference_flow is not None else "not_requested"
            ),
        )
    inlet_k = request.inlet_temperature.to_si("K")
    study_domain = _domain_k(request.study_domain)
    applicability = model_applicability(request)
    reference_flow = (
        request.reference_flow.to_si("mol/s")
        if request.reference_flow is not None
        else None
    )
    try:
        if request.model_kind == "full_95_11":
            required_flow = required_circulation_mol_s(
                heat_w, mxc_temperature_k, inlet_k, applicability
            )
        else:
            assert request.beta is not None
            required_flow = required_reduced_circulation_mol_s(
                heat_w,
                mxc_temperature_k,
                request.beta.to_si("J/(mol*K^2)"),
                applicability,
            )
    except ModelInputError as error:
        if error.code in {"FLOW_OUT_OF_DOMAIN", "FLOW_NONCOOLING"}:
            outcome = PackageOutcome(
                state="out_of_domain", reason=f"{error.code}: {error}"
            )
        else:
            outcome = PackageOutcome(state="failed", reason=f"{error.code}: {error}")
        return _result(
            request,
            outcome,
            heat_w=heat_w,
            mxc_k=mxc_temperature_k,
            inlet_k=inlet_k,
            available_flow=limit_mol_s,
            applicability="out_of_domain" if outcome.state == "out_of_domain" else None,
            reference_flow=reference_flow,
            crossing_status=(
                "unavailable" if reference_flow is not None else "not_requested"
            ),
        )
    met = required_flow <= limit_mol_s if limit_mol_s is not None else None
    crossing = None
    crossing_status: CrossingStatus = "not_requested"
    crossing_reason = None
    if reference_flow is not None:
        try:
            crossing = reference_crossing_for_request_k(
                request, heat_w, reference_flow, applicability
            )
        except ModelInputError as error:
            crossing_status = "failed"
            crossing_reason = f"{error.code}: {error}"
        else:
            if crossing is None:
                crossing_status = "zero_load"
            elif not study_domain[0] <= crossing <= study_domain[1]:
                crossing_status = "out_of_domain"
                crossing_reason = "reference crossing is outside the study domain"
                crossing = None
            elif applicability.kind == "bounded":
                assert applicability.minimum_k is not None
                assert applicability.maximum_k is not None
                if not applicability.minimum_k <= crossing <= applicability.maximum_k:
                    crossing_status = "out_of_domain"
                    crossing_reason = (
                        "reference crossing is outside model applicability"
                    )
                    crossing = None
                else:
                    crossing_status = "available"
            else:
                crossing_status = "screening_only"
    return _result(
        request,
        PackageOutcome(state="available"),
        heat_w=heat_w,
        mxc_k=mxc_temperature_k,
        inlet_k=inlet_k,
        required_flow=required_flow,
        available_flow=limit_mol_s,
        flow_limit_met=met,
        reference_flow=reference_flow,
        crossing=crossing,
        crossing_status=crossing_status,
        crossing_reason=crossing_reason,
    )


def model_applicability(request: CirculationRequest) -> CirculationApplicability:
    """Keep the study sweep separate from a sourced model validity domain."""
    domain = request.model_applicability_domain
    if domain is None:
        return CirculationApplicability("screening_only")
    return CirculationApplicability("bounded", *_domain_k(domain))


def selected_heat_load_w(
    request: CirculationRequest, selected_stage_heat_w: float | None
) -> float | None:
    """Resolve only physical heat; a stage total cannot mean incremental heat."""
    if request.heat_load_source == "specified_heat":
        assert request.specified_heat is not None
        return request.specified_heat.to_si("W")
    if request.heat_load_basis != "total_heat":
        return None
    return selected_stage_heat_w


def reference_crossing_for_request_k(
    request: CirculationRequest,
    heat_w: float,
    flow_mol_s: float,
    applicability: CirculationApplicability,
) -> float | None:
    """Compute an algebraic crossing for the request's selected flow model."""
    if request.model_kind == "full_95_11":
        return reference_flow_crossing_k(
            heat_w,
            flow_mol_s,
            applicability,
            fixed_inlet_temperature_k=request.inlet_temperature.to_si("K"),
        )
    if heat_w == 0.0:
        return None
    assert request.beta is not None
    denominator = flow_mol_s * request.beta.to_si("J/(mol*K^2)")
    if not math.isfinite(denominator) or denominator <= 0.0:
        raise ModelInputError("FLOW_RESULT_INVALID", "reference flow factor is invalid")
    radicand = heat_w / denominator
    if not math.isfinite(radicand) or radicand <= 0.0:
        raise ModelInputError(
            "FLOW_RESULT_INVALID", "reference crossing exceeds finite range"
        )
    return math.sqrt(radicand)


def _domain_k(domain: TemperatureDomain) -> tuple[float, float]:
    return domain.minimum.to_si("K"), domain.maximum.to_si("K")


def _result(
    request: CirculationRequest,
    outcome: PackageOutcome,
    *,
    applicability: Literal["applicable", "screening_only", "out_of_domain"]
    | None = None,
    heat_w: float | None = None,
    mxc_k: float | None = None,
    inlet_k: float | None = None,
    required_flow: float | None = None,
    available_flow: float | None = None,
    flow_limit_met: bool | None = None,
    reference_flow: float | None = None,
    crossing: float | None = None,
    crossing_status: CrossingStatus = "not_requested",
    crossing_reason: str | None = None,
) -> CirculationStudyResult:
    if applicability is None:
        applicability = (
            "applicable"
            if request.model_applicability_domain is not None
            else "screening_only"
        )
    return CirculationStudyResult(
        outcome=outcome,
        applicability=applicability,
        model_id=request.model_id,
        model_version=request.model_version,
        heat_load_w=heat_w,
        mxc_temperature_k=mxc_k,
        inlet_temperature_k=inlet_k,
        required_flow_mol_s=required_flow,
        available_flow_limit_mol_s=available_flow,
        flow_limit_met=flow_limit_met,
        reference_flow_mol_s=reference_flow,
        reference_crossing_k=crossing,
        reference_crossing_status=crossing_status,
        reference_crossing_reason=crossing_reason,
    )
