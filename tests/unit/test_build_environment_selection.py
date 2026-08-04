import sys
from importlib import metadata
from pathlib import Path

import pytest
from packaging.utils import canonicalize_name
from tools.desktop.build_inventory import environment_inventory


def distribution(root: Path, name: str, version: str) -> None:
    directory = (
        root / f"{canonicalize_name(name).replace('-', '_')}-{version}.dist-info"
    )
    directory.mkdir(parents=True)
    (directory / "METADATA").write_text(
        f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n",
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    ("selected_name", "installed_name"),
    (
        ("PySide6", "PySide6"),
        ("PySide6", "pyside6"),
        ("PySide6-Addons", "pyside6_addons"),
        ("Shiboken6", "shiboken6"),
    ),
)
def test_inventory_matches_first_selected_metadata_provider(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    selected_name: str,
    installed_name: str,
) -> None:
    selected, installed = tmp_path / "selected", tmp_path / "installed"
    distribution(selected, selected_name, "6.11.2")
    distribution(installed, installed_name, "6.10.0")
    monkeypatch.setattr(sys, "path", [str(selected), str(installed)])
    name = canonicalize_name(selected_name)
    assert metadata.distribution(name).version == "6.11.2"
    assert len(tuple(metadata.distributions())) == 2
    assert environment_inventory()["packages"] == {name: "6.11.2"}
    assert sys.path == [str(selected), str(installed)]


def test_single_provider_schema_and_sorted_lock_are_preserved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    distribution(tmp_path, "Zed_Package", "2.1")
    distribution(tmp_path, "Alpha-Package", "1.0")
    monkeypatch.setattr(sys, "path", [str(tmp_path)])
    environment = environment_inventory()
    assert set(environment) == {
        "python",
        "platform",
        "machine",
        "mac_version",
        "libc",
        "packages",
    }
    assert environment["python"] == sys.version
    packages = environment["packages"]
    assert packages == {"alpha-package": "1.0", "zed-package": "2.1"}
    assert isinstance(packages, dict)
    assert list(packages) == ["alpha-package", "zed-package"]
    assert "".join(f"{name}=={version}\n" for name, version in packages.items()) == (
        "alpha-package==1.0\nzed-package==2.1\n"
    )
