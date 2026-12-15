"""A frozen app must not hide Python dependencies outside its notice inventory."""

import json
import platform
import shutil
import sys
import zipfile
from importlib import metadata
from pathlib import Path
from types import SimpleNamespace

import pytest
from tools.desktop import frozen_python_notice_audit as audit


def _write(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload))


@pytest.fixture
def frozen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, Path, dict[str, list[str]], set[str]]:
    bundle = tmp_path / "CryoOpt"
    notices = tmp_path / "notices"
    executable = bundle / ("CryoOpt.exe" if sys.platform == "win32" else "CryoOpt")
    executable.parent.mkdir()
    executable.write_bytes(b"synthetic executable")
    (bundle / "_internal").mkdir()
    with zipfile.ZipFile(bundle / "_internal/base_library.zip", "w") as base_library:
        base_library.writestr("collections/__init__.pyc", b"stdlib")
    owners = {"PIL": ["Pillow"]}
    modules = {"cryoopt.gui", "math", "PIL.Image", "_pyi_rth_utils.qt"}
    archive = SimpleNamespace(
        toc={
            "launcher": (0, 0, 0, 0, "s"),
            "pyimod01_archive": (0, 0, 0, 0, "m"),
            "PYZ.pyz": (0, 0, 0, 0, "z"),
        },
        open_embedded_archive=lambda name: SimpleNamespace(
            toc={module: (0, 0, 0) for module in modules}
        ),
    )
    monkeypatch.setattr(audit, "_carchive_reader", lambda path: archive)
    monkeypatch.setattr(metadata, "packages_distributions", lambda: owners)
    real_version = metadata.version
    known_versions = {"pyinstaller": "6.22.2", "Pillow": "12.3.0"}
    monkeypatch.setattr(
        metadata,
        "version",
        lambda name: (
            known_versions[name] if name in known_versions else real_version(name)
        ),
    )
    records = [
        {"name": "cryoopt", "version": "0.1.0a2"},
        {"name": "pillow", "version": "12.3.0"},
    ]
    runtime = {
        "providers": {
            "cpython": {"status": "collected", "version": platform.python_version()},
            "pyinstaller": {"status": "collected", "version": "6.22.2"},
        }
    }
    for root in (notices, bundle / "_internal/cryoopt-notices"):
        _write(root / "inventory.json", records)
        _write(root / "runtime/inventory.json", runtime)
        (root / "INDEX.md").write_text("CryoOpt third-party notices\n")
    return bundle, notices, owners, modules


@pytest.mark.parametrize(
    "destination", ("PIL/_imaging.abi3.so", r"PIL\_imaging.cp313-win_amd64.pyd")
)
def test_archive_and_native_extension_match_notices(
    frozen: tuple[Path, Path, dict[str, list[str]], set[str]],
    destination: str,
) -> None:
    bundle, notices, _, modules = frozen
    extension = bundle / "_internal" / destination.replace("\\", "/")
    extension.parent.mkdir(parents=True)
    extension.write_bytes(b"native extension")
    record: list[object] = [None] * 20
    record[14] = [(name, str(bundle / "module.py"), "PYMODULE") for name in modules]
    record[15] = [(destination, str(extension), "EXTENSION")]
    analysis = bundle.parent / "Analysis-00.toc"
    analysis.write_text(repr(tuple(record)))
    result = audit.audit_frozen_python_notices(bundle, notices, analysis_toc=analysis)
    assert result["status"] == "passed"
    assert result["analysis_verified"] is True
    assert result["third_party_distributions"] == ["pillow"]


@pytest.mark.parametrize(
    "destination",
    ("", ".", "../x.so", "/x.so", r"PIL\..\x.pyd", r"C:\x.pyd", "C:x.pyd", r"\x.pyd"),
)
def test_extension_must_stay_inside_the_bundle(
    tmp_path: Path, destination: str
) -> None:
    record: list[object] = [None] * 20
    record[14] = []
    record[15] = [(destination, str(tmp_path / "x.pyd"), "EXTENSION")]
    analysis = tmp_path / "Analysis-00.toc"
    analysis.write_text(repr(tuple(record)))
    with pytest.raises(ValueError, match="Unsafe PyInstaller extension destination"):
        audit._analysis_modules(analysis)


def test_unnotified_dev_modules_are_rejected(
    frozen: tuple[Path, Path, dict[str, list[str]], set[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bundle, notices, owners, modules = frozen
    modules.update({"hypothesis.core", "pandas.core.frame", "pytest"})
    owners.update(hypothesis=["hypothesis"], pandas=["pandas"], pytest=["pytest"])
    monkeypatch.setattr(
        metadata,
        "version",
        lambda name: "6.22.2" if name == "pyinstaller" else "12.3.0",
    )
    with pytest.raises(ValueError, match="hypothesis, pandas, pytest"):
        audit.audit_frozen_python_notices(bundle, notices)


def test_namespace_requires_every_owner_notice(
    frozen: tuple[Path, Path, dict[str, list[str]], set[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bundle, notices, owners, modules = frozen
    modules.add("PySide6.QtCore")
    owners["PySide6"] = ["PySide6", "PySide6_Addons", "PySide6_Essentials"]
    monkeypatch.setattr(
        metadata,
        "version",
        lambda name: "6.22.2" if name == "pyinstaller" else "6.11.2",
    )
    with pytest.raises(ValueError, match="pyside6-addons, pyside6-essentials"):
        audit.audit_frozen_python_notices(bundle, notices)


def test_plain_package_so_is_audited_but_dylib_is_not(
    frozen: tuple[Path, Path, dict[str, list[str]], set[str]],
) -> None:
    bundle, notices, _, _ = frozen
    plain = bundle / "_internal/mypy/native.so"
    plain.parent.mkdir()
    plain.write_bytes(b"native Python package")
    dylib = bundle / "_internal/QtWebEngineCore.framework/QtWebEngineCore.dylib"
    dylib.parent.mkdir()
    dylib.write_bytes(b"native Qt library")
    with pytest.raises(ValueError, match="unknown Python owners: mypy"):
        audit.audit_frozen_python_notices(bundle, notices)


def test_macos_bundle_layout_is_audited(
    frozen: tuple[Path, Path, dict[str, list[str]], set[str]],
) -> None:
    bundle, notices, _, _ = frozen
    app = bundle.parent / "CryoOpt.app"
    (app / "Contents/MacOS").mkdir(parents=True)
    (app / "Contents/Resources").mkdir()
    (app / "Contents/Frameworks/PIL").mkdir(parents=True)
    executable = bundle / ("CryoOpt.exe" if sys.platform == "win32" else "CryoOpt")
    shutil.copyfile(executable, app / "Contents/MacOS/CryoOpt")
    shutil.copyfile(
        bundle / "_internal/base_library.zip",
        app / "Contents/Resources/base_library.zip",
    )
    shutil.copytree(
        bundle / "_internal/cryoopt-notices",
        app / "Contents/Resources/cryoopt-notices",
    )
    (app / "Contents/Frameworks/PIL/_imaging.abi3.so").write_bytes(b"extension")
    assert audit.audit_frozen_python_notices(app, notices)["status"] == "passed"


def test_windows_executable_is_used_for_frozen_notice_audit(
    frozen: tuple[Path, Path, dict[str, list[str]], set[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bundle, notices, _, _ = frozen
    original = bundle / ("CryoOpt.exe" if sys.platform == "win32" else "CryoOpt")
    executable = bundle / "CryoOpt.exe"
    if original != executable:
        original.rename(executable)
    reader = audit._carchive_reader
    opened: list[Path] = []

    def read(path: Path) -> object:
        opened.append(path)
        archive = reader(path)
        archive.toc["pyimod04_pywin32"] = (0, 0, 0, 0, "m")
        return archive

    monkeypatch.setattr(audit, "_carchive_reader", read)
    monkeypatch.setattr(sys, "platform", "win32")
    assert audit.audit_frozen_python_notices(bundle, notices)["status"] == "passed"
    assert opened == [executable]


def test_unnoticed_base_library_code_is_rejected(
    frozen: tuple[Path, Path, dict[str, list[str]], set[str]],
) -> None:
    bundle, notices, _, _ = frozen
    with zipfile.ZipFile(bundle / "_internal/base_library.zip", "a") as archive:
        archive.writestr("unknown_module.pyc", b"bytecode")
    with pytest.raises(ValueError, match="unknown Python owners: unknown_module"):
        audit.audit_frozen_python_notices(bundle, notices)


def test_only_the_build_interpreter_config_can_have_a_hyphenated_name(
    frozen: tuple[Path, Path, dict[str, list[str]], set[str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bundle, notices, _, modules = frozen
    config = "_sysconfigdata__linux_aarch64-linux-gnu"
    monkeypatch.setattr(audit, "_SYSCONFIG_MODULE", config)
    modules.add(config)
    assert audit.audit_frozen_python_notices(bundle, notices)["status"] == "passed"

    for name in ("_sysconfigdata__linux_other-gnu", "invalid-name", "../module"):
        modules.add(name)
        with pytest.raises(ValueError, match="invalid Python module name"):
            audit.audit_frozen_python_notices(bundle, notices)
        modules.remove(name)
    modules.add("_sysconfigdata_unknown")
    with pytest.raises(ValueError, match="unknown Python owners"):
        audit.audit_frozen_python_notices(bundle, notices)


def test_unknown_module_and_analysis_drift_fail_closed(
    frozen: tuple[Path, Path, dict[str, list[str]], set[str]],
) -> None:
    bundle, notices, _, modules = frozen
    modules.add("unknown_module")
    with pytest.raises(ValueError, match="unknown Python owners: unknown_module"):
        audit.audit_frozen_python_notices(bundle, notices)
    modules.remove("unknown_module")
    record: list[object] = [None] * 20
    record[14] = [("cryoopt.gui", str(bundle / "module.py"), "PYMODULE")]
    record[15] = []
    analysis = bundle.parent / "Analysis-00.toc"
    analysis.write_text(repr(tuple(record)))
    with pytest.raises(ValueError, match="differ from PyInstaller Analysis"):
        audit.audit_frozen_python_notices(bundle, notices, analysis_toc=analysis)


def test_bundled_notice_must_match_build_input(
    frozen: tuple[Path, Path, dict[str, list[str]], set[str]],
) -> None:
    bundle, notices, _, _ = frozen
    (bundle / "_internal/cryoopt-notices/inventory.json").write_text("[]")
    with pytest.raises(ValueError, match="Bundled notice differs"):
        audit.audit_frozen_python_notices(bundle, notices)


def test_bundled_notice_index_is_required(
    frozen: tuple[Path, Path, dict[str, list[str]], set[str]],
) -> None:
    bundle, notices, _, _ = frozen
    (bundle / "_internal/cryoopt-notices/INDEX.md").unlink()
    with pytest.raises(ValueError, match="notice index missing"):
        audit.audit_frozen_python_notices(bundle, notices)
