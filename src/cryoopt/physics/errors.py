"""Errors raised when a physical model cannot evaluate its inputs."""


class ModelInputError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
