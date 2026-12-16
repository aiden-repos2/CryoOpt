"""Shared PyInstaller collection policy for desktop builds."""

# These modules are present in the build environment but are not runtime
# dependencies.  Excluding both public and private roots prevents optional
# import discovery from putting development tools into the application.
PYINSTALLER_EXCLUDES: tuple[str, ...] = (
    "_hypothesis_ftz_detector",
    "_hypothesis_globals",
    "_pytest",
    "_tkinter",
    "hypothesis",
    "iniconfig",
    "librt",
    "mypy",
    "mypy_extensions",
    "pandas",
    "pluggy",
    "py",
    "pydantic.mypy",
    "pydantic.v1.mypy",
    "pygments",
    "pytest",
    "readline",
    "setuptools",
    "sortedcontainers",
    "tkinter",
)
