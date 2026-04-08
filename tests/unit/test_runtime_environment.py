from cryoopt.application.runtime_environment import (
    ANALYSIS_DEPENDENCIES,
    EXPORT_DEPENDENCIES,
    current_environment,
)


def test_analysis_environment_records_numerically_relevant_dependencies() -> None:
    environment = current_environment()

    names = tuple(item.partition("==")[0] for item in environment.dependencies)
    assert names == tuple(sorted(ANALYSIS_DEPENDENCIES))
    assert {"numpy", "pint", "pydantic", "scipy"} == set(names)
    assert environment.python_version
    assert environment.platform


def test_export_environment_adds_renderer_identity() -> None:
    environment = current_environment(EXPORT_DEPENDENCIES)

    names = tuple(item.partition("==")[0] for item in environment.dependencies)
    assert names == tuple(sorted(EXPORT_DEPENDENCIES))
    assert "matplotlib" in names
