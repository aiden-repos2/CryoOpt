"""Protect the open project when a worker publishes a derived output."""

from pathlib import Path


def protect_project_output(path: str, source_path: str | None) -> Path:
    destination = Path(path)
    if destination.is_symlink() or (
        source_path is not None and destination.resolve() == Path(source_path).resolve()
    ):
        raise ValueError(
            "An export cannot replace the opened project or a symbolic link."
        )
    return destination
