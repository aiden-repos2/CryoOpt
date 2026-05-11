"""Check two saved runs against the requested tolerances."""

from decimal import Context, Decimal, localcontext
from typing import Literal, cast

from cryoopt.analysis.reproducibility_models import ReproducibilityEvaluation
from cryoopt.analysis.reproducibility_values import (
    NumericValue,
    compatibility_values,
    nonnumeric_values,
    numeric_values,
)
from cryoopt.contracts.reproducibility import (
    ObservationStatus,
    QuantityKind,
    ReproducibilityMismatch,
    ReproducibilityObservation,
    ReproducibilityStatus,
    ReproducibilityTolerancePolicy,
)
from cryoopt.contracts.run import AnalysisRun
from cryoopt.fingerprint_encoding import canonical_json_bytes


def compare_run_reproducibility(
    baseline: AnalysisRun,
    candidate: AnalysisRun,
    policy: ReproducibilityTolerancePolicy,
) -> ReproducibilityEvaluation:
    """Compare scientific outputs without weakening their exact identities."""
    compatibility = _mismatches(
        compatibility_values(baseline), compatibility_values(candidate)
    )
    if compatibility:
        return ReproducibilityEvaluation(
            status=ReproducibilityStatus.INCOMPATIBLE,
            observations=(),
            compatibility_mismatches=compatibility,
            nonnumeric_mismatches=(),
        )

    with localcontext(Context(prec=28)):
        observations, missing = _observations(
            numeric_values(baseline), numeric_values(candidate), policy
        )
    categorical = _mismatches(nonnumeric_values(baseline), nonnumeric_values(candidate))
    nonnumeric = tuple(sorted((*missing, *categorical), key=lambda item: item.path))
    exact_identity = baseline.result_fingerprint == candidate.result_fingerprint
    has_outside = bool(nonnumeric) or any(
        item.status is ObservationStatus.OUTSIDE_TOLERANCE for item in observations
    )
    has_change = any(
        item.status is ObservationStatus.WITHIN_TOLERANCE for item in observations
    )
    if exact_identity:
        if has_outside or has_change:
            raise ValueError("equal result fingerprints have contradictory content")
        status = ReproducibilityStatus.EXACT
    elif has_outside:
        status = ReproducibilityStatus.OUTSIDE_TOLERANCE
    elif has_change:
        status = ReproducibilityStatus.WITHIN_TOLERANCE
    else:
        raise ValueError("result projection does not explain fingerprint difference")
    return ReproducibilityEvaluation(
        status=status,
        observations=observations,
        compatibility_mismatches=(),
        nonnumeric_mismatches=nonnumeric,
    )


def _observations(
    baseline: dict[str, NumericValue],
    candidate: dict[str, NumericValue],
    policy: ReproducibilityTolerancePolicy,
) -> tuple[
    tuple[ReproducibilityObservation, ...],
    tuple[ReproducibilityMismatch, ...],
]:
    observations: list[ReproducibilityObservation] = []
    missing: list[ReproducibilityMismatch] = []
    for path in sorted(set(baseline) | set(candidate)):
        if path not in baseline or path not in candidate:
            missing.append(
                ReproducibilityMismatch(
                    path=path,
                    baseline_value_json=_projected_number(baseline.get(path)),
                    candidate_value_json=_projected_number(candidate.get(path)),
                )
            )
            continue
        baseline_kind, baseline_unit, baseline_value = baseline[path]
        candidate_kind, candidate_unit, candidate_value = candidate[path]
        if (baseline_kind, baseline_unit) != (candidate_kind, candidate_unit):
            raise ValueError("numeric projection assigns inconsistent quantity types")
        if baseline_value is None or candidate_value is None:
            if baseline_value != candidate_value:
                missing.append(
                    ReproducibilityMismatch(
                        path=path,
                        baseline_value_json=_number_json(baseline_value),
                        candidate_value_json=_number_json(candidate_value),
                    )
                )
            continue
        kind = QuantityKind(baseline_kind)
        rule = policy.rule_for(kind)
        error = abs(
            Decimal.from_float(baseline_value) - Decimal.from_float(candidate_value)
        )
        scale = max(
            abs(Decimal.from_float(baseline_value)),
            abs(Decimal.from_float(candidate_value)),
        )
        limit = Decimal.from_float(rule.absolute_tolerance) + (
            Decimal.from_float(rule.relative_tolerance) * scale
        )
        status = (
            ObservationStatus.EXACT
            if error == 0
            else ObservationStatus.WITHIN_TOLERANCE
            if error <= limit
            else ObservationStatus.OUTSIDE_TOLERANCE
        )
        observations.append(
            ReproducibilityObservation(
                path=path,
                quantity_kind=kind,
                unit=cast(Literal["W", "kg", "s", "dB", "1"], baseline_unit),
                baseline_value=baseline_value,
                candidate_value=candidate_value,
                absolute_error_decimal=str(error),
                tolerance_limit_decimal=str(limit),
                status=status,
            )
        )
    return tuple(observations), tuple(missing)


def _mismatches(
    baseline: dict[str, str], candidate: dict[str, str]
) -> tuple[ReproducibilityMismatch, ...]:
    mismatches = []
    for path in sorted(set(baseline) | set(candidate)):
        first = baseline.get(path)
        second = candidate.get(path)
        if first != second:
            mismatches.append(
                ReproducibilityMismatch(
                    path=path,
                    baseline_value_json=first,
                    candidate_value_json=second,
                )
            )
    return tuple(mismatches)


def _number_json(value: float | None) -> str:
    return canonical_json_bytes(value).decode("utf-8")


def _projected_number(value: NumericValue | None) -> str | None:
    return None if value is None else _number_json(value[2])


__all__ = ["compare_run_reproducibility"]
