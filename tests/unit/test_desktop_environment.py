import os
from pathlib import Path

import pytest
from tools.desktop.verify_bundle import isolated_environment


@pytest.mark.parametrize("name", ("DYLD_FRAMEWORK_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH"))
@pytest.mark.parametrize("platform", (None, "offscreen"))
def test_isolated_environment_discards_inherited_provider_search_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    platform: str | None,
) -> None:
    monkeypatch.setenv(name, str(tmp_path / "development-runtime"))
    environment = isolated_environment(tmp_path, platform)
    leaked = name in environment
    assert not leaked, f"inherited {name} must not select a verification provider"


@pytest.mark.parametrize("platform", (None, "offscreen"))
def test_isolated_environment_preserves_parent_and_explicit_configuration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, platform: str | None
) -> None:
    monkeypatch.setenv("DYLD_FRAMEWORK_PATH", "parent-framework-path")
    monkeypatch.setenv("QT_QPA_PLATFORM_PLUGIN_PATH", "parent-plugin-path")
    monkeypatch.setenv("QT_QPA_PLATFORM", "parent-platform")
    monkeypatch.setenv("CRYOOPT_TEST_UNRELATED_ENV", "preserved exactly")
    monkeypatch.setenv("QT_LOGGING_RULES", "test.category.debug=true")
    before = dict(os.environ)

    environment = isolated_environment(tmp_path, platform)

    parent_unchanged = dict(os.environ) == before
    assert parent_unchanged, "building the child environment must not modify os.environ"
    chosen_platform = environment.get("QT_QPA_PLATFORM")
    assert chosen_platform == platform
    expected = {
        "CRYOOPT_TEST_UNRELATED_ENV": "preserved exactly",
        "QT_LOGGING_RULES": "test.category.debug=true",
        "PATH": os.defpath,
        "PYTHONNOUSERSITE": "1",
        "XDG_CACHE_HOME": str(tmp_path / "cache"),
        "XDG_CONFIG_HOME": str(tmp_path / "config"),
        "XDG_DATA_HOME": str(tmp_path / "data"),
        "MPLCONFIGDIR": str(tmp_path / "matplotlib"),
    }
    actual = {name: environment.get(name) for name in expected}
    assert actual == expected
    environment["CRYOOPT_TEST_UNRELATED_ENV"] = "child-only change"
    parent_unchanged = dict(os.environ) == before
    assert parent_unchanged, "the returned environment must be an independent copy"
