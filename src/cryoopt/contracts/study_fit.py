"""Declared response-fit families and optional held-out error threshold."""

from typing import Literal

from pydantic import Field, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.identifiers import Identifier, Sha256Digest, Version
from cryoopt.contracts.quantities import QuantityValue
from cryoopt.contracts.response_datasets import ResponseDataset
from cryoopt.fingerprint_encoding import canonical_json_fingerprint

FitFamily = Literal[
    "plate_isolated_50",
    "plate_isolated_4",
    "plate_additive",
    "plate_bilinear",
    "mxc_affine",
    "mxc_sqrt",
]
FitMetric = Literal["mae", "rmse", "max_absolute_error"]


class FitCriterion(FrozenContract):
    intended_use: str = Field(min_length=1, max_length=1000)
    metric: FitMetric
    tolerance: QuantityValue
    declared_before_evaluation: bool
    source_note: str = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def validate_tolerance(self) -> "FitCriterion":
        if self.tolerance.to_si("K") < 0:
            raise ValueError("fit tolerance must be nonnegative")
        return self


class ResponseFitRequest(FrozenContract):
    model_id: Literal["SM-FIT-001"] = "SM-FIT-001"
    model_version: Version = "1.0.0"
    dataset_id: Identifier
    candidate_families: tuple[FitFamily, ...] = Field(min_length=1)
    loss: Literal["temperature_squared_error"] = "temperature_squared_error"
    criterion: FitCriterion | None = None
    accepted_input_hash: Sha256Digest | None = None

    @model_validator(mode="after")
    def unique_families(self) -> "ResponseFitRequest":
        if len(set(self.candidate_families)) != len(self.candidate_families):
            raise ValueError("fit candidate families must be unique")
        if self.accepted_input_hash is not None and len(self.candidate_families) != 1:
            raise ValueError("an accepted response must select one fitted family")
        return self

    def input_hash(self, dataset: ResponseDataset) -> str:
        """Bind the selected method to its data, context, source and held-out split."""
        return canonical_json_fingerprint(
            {
                "request": self.model_dump(
                    mode="json", exclude={"accepted_input_hash"}
                ),
                "dataset": dataset.model_dump(mode="json"),
            }
        )

    def check_acceptance(self, dataset: ResponseDataset) -> None:
        if (
            self.accepted_input_hash is not None
            and self.accepted_input_hash != self.input_hash(dataset)
        ):
            raise ValueError(
                "The accepted fit or its measurements have changed. "
                "Review the updated data and accept a new fit."
            )
