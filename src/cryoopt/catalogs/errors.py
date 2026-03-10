"""Catalog lookup errors and their diagnostic codes."""

from collections.abc import Mapping
from types import MappingProxyType

type CatalogErrorContextValue = str | tuple[str, ...]


class CatalogResolutionError(LookupError):
    """A catalog record could not be registered or found."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        context: Mapping[str, CatalogErrorContextValue] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.context: Mapping[str, CatalogErrorContextValue] = MappingProxyType(
            dict(context or {})
        )
