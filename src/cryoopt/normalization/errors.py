"""Normalization-boundary failures."""


class NormalizationError(ValueError):
    """A validated boundary object cannot become a complete SI input."""
