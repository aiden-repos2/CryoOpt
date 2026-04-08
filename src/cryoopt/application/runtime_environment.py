"""Record the package versions used to produce a result."""

import locale
import platform
from importlib.metadata import version

from cryoopt.contracts.run import RunEnvironment

ANALYSIS_DEPENDENCIES = ("numpy", "pint", "pydantic", "scipy")
EXPORT_DEPENDENCIES = (*ANALYSIS_DEPENDENCIES, "matplotlib")


def current_environment(
    dependencies: tuple[str, ...] = ANALYSIS_DEPENDENCIES,
) -> RunEnvironment:
    versions = tuple(sorted(f"{name}=={version(name)}" for name in dependencies))
    return RunEnvironment(
        python_version=platform.python_version(),
        platform=platform.platform(),
        dependencies=versions,
        locale=locale.getlocale()[0],
    )


__all__ = [
    "ANALYSIS_DEPENDENCIES",
    "EXPORT_DEPENDENCIES",
    "current_environment",
]
