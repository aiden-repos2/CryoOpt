"""Errors raised when a physical model cannot evaluate its inputs."""

from collections.abc import Mapping
from types import MappingProxyType

type ModelErrorContextValue = bool | int | float | str


class ModelInputError(ValueError):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        context: Mapping[str, ModelErrorContextValue] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.context: Mapping[str, ModelErrorContextValue] = MappingProxyType(
            dict(context or {})
        )
