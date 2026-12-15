"""Matched build routing keeps selection ahead of metadata and stock startup."""

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from tools.desktop import build, matched_packaging, matched_spec_inputs
from tools.desktop.matched_build import MatchedBuildInput

from cryoopt.gui.qt_runtime_bootstrap import _LOADER_OVERRIDES


def _context(output: Path) -> MatchedBuildInput:
    return cast(
        MatchedBuildInput,
        SimpleNamespace(
            manifest_path=output / "runtime/qt-runtime.json",
            manifest=SimpleNamespace(
                root=output / "runtime", python_root=output / "runtime/python"
            ),
        ),
    )


def test_matched_command_passes_checked_record_as_spec_argument(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorded = []
    context = _context(tmp_path)
    monkeypatch.setattr(
        matched_packaging, "write_build_record", lambda *args: recorded.append(args)
    )
    command = matched_packaging.matched_command(
        tmp_path / "source", tmp_path, ("cryoopt", "pyside6"), context
    )
    assert recorded == [(context, tmp_path / "qt-build-record.json")]
    assert command[-3:] == [
        "--",
        "--build-record",
        str(tmp_path / "qt-build-record.json"),
    ]
    assert command[command.index("--") - 1] == str(
        tmp_path / "source/tools/desktop/matched_runtime.spec"
    )
    assert "--paths" not in command and "--onedir" not in command
    assert json.loads((tmp_path / "qt-build-packages.json").read_text()) == {
        "packages": ["cryoopt", "pyside6"]
    }


def test_build_child_uses_selected_path_first_without_inherited_loader_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    context = _context(tmp_path)
    overrides = (
        *_LOADER_OVERRIDES,
        "QML2_IMPORT_PATH",
        "QML_IMPORT_PATH",
    )
    for name in overrides:
        monkeypatch.setenv(name, "outside-runtime")
    monkeypatch.setenv("PYTHONPATH", "outside-checkout")
    result = matched_packaging.build_environment(tmp_path / "source", tmp_path, context)
    assert result["PYTHONPATH"].split(os.pathsep) == [
        str(tmp_path / "runtime/python"),
        str(tmp_path / "source/src"),
        str(tmp_path / "source"),
    ]
    assert all(name not in result for name in overrides)
    assert result["PYTHONDONTWRITEBYTECODE"] == "1"
    assert result["PYINSTALLER_STRICT_BUNDLE_CODESIGN_ERROR"] == "1"
    assert result["PYINSTALLER_VERIFY_BUNDLE_SIGNATURE"] == "1"
    assert result["PYINSTALLER_CONFIG_DIR"] == str(tmp_path / "pyinstaller-cache")
    assert os.environ["QT_PLUGIN_PATH"] == "outside-runtime"


def test_ordinary_build_has_no_matched_selection(tmp_path: Path) -> None:
    result = matched_packaging.build_environment(tmp_path / "source", tmp_path)
    assert result["PYTHONPATH"].split(os.pathsep) == [
        str(tmp_path / "source/src"),
        str(tmp_path / "source"),
    ]


@pytest.mark.parametrize("order", ["valid", "missing", "duplicate", "late", "no-stock"])
def test_runtime_hook_must_be_present_before_stock_hook(
    tmp_path: Path, order: str
) -> None:
    hook = tmp_path / "rthook_matched_qt.py"
    early = ("early", str(hook), "PYSOURCE")
    stock = ("stock", str(tmp_path / "pyi_rth_pyside6.py"), "PYSOURCE")
    sequences = {
        "valid": [early, stock],
        "missing": [stock],
        "duplicate": [early, early, stock],
        "late": [stock, early],
        "no-stock": [early],
    }
    if order == "valid":
        matched_spec_inputs.verify_runtime_hook_order(sequences[order], hook)
    else:
        with pytest.raises(ValueError):
            matched_spec_inputs.verify_runtime_hook_order(sequences[order], hook)


@pytest.mark.parametrize(
    "packages",
    [
        ["cryoopt", "pyside6"],
        [],
        ["cryoopt", "cryoopt"],
        ["bad/name"],
        [False],
        "not-a-list",
    ],
)
def test_spec_loads_its_own_bounded_package_record(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    packages: Any,
) -> None:
    context = _context(tmp_path)
    record = tmp_path / "qt-build-record.json"
    record.write_text("{}")
    (tmp_path / "qt-build-packages.json").write_text(json.dumps({"packages": packages}))
    monkeypatch.setattr(matched_spec_inputs, "load_build_record", lambda _: context)
    argv = [
        str(tmp_path / "source/tools/desktop/matched_runtime.spec"),
        "--build-record",
        str(record),
    ]
    if packages == ["cryoopt", "pyside6"]:
        assert matched_spec_inputs.spec_inputs(argv) == (
            context,
            tmp_path / "source",
            tmp_path,
            tuple(packages),
        )
    else:
        with pytest.raises(ValueError):
            matched_spec_inputs.spec_inputs(argv)


def test_spec_rejects_another_output_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = tmp_path / "foreign-record.json"
    record.write_text("{}")
    monkeypatch.setattr(
        matched_spec_inputs, "load_build_record", lambda _: _context(tmp_path)
    )
    with pytest.raises(ValueError, match="own build record"):
        matched_spec_inputs.spec_inputs(
            [
                str(tmp_path / "source/tools/desktop/matched_runtime.spec"),
                "--build-record",
                str(record),
            ]
        )


@pytest.mark.parametrize("audit_failure", [False, True])
def test_matched_driver_selects_before_metadata_and_finalizes_before_inventory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    audit_failure: bool,
) -> None:
    output = tmp_path / "build"
    context = _context(output)
    events: list[str] = []
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build",
            "--source",
            str(tmp_path / "source"),
            "--output",
            str(output),
            "--qt-runtime-manifest",
            str(tmp_path / "input.json"),
        ],
    )
    monkeypatch.setattr(
        build, "source_revision", lambda _: {"dirty": False, "revision": "test"}
    )
    monkeypatch.setattr(build, "snapshot_source", lambda *_: {})
    monkeypatch.setattr(build, "prepare_icon", lambda *_: None)
    monkeypatch.setattr(build, "prepare_matched_build", lambda *_: context)

    def selected(_: MatchedBuildInput) -> dict[str, object]:
        events.append("selected")
        return {}

    def environment() -> dict[str, object]:
        assert events == ["selected"]
        events.append("metadata")
        return {"packages": {}}

    def notices(*_: Any) -> tuple[str, ...]:
        assert events == ["selected", "metadata"]
        events.append("notices")
        return ()

    monkeypatch.setattr(build, "select_build_runtime", selected)
    monkeypatch.setattr(build, "environment_inventory", environment)
    monkeypatch.setattr(build, "prepare_notices", notices)

    def python_audit(
        bundle: Path, notice_root: Path, *, analysis_toc: Path
    ) -> dict[str, object]:
        expected = "CryoOpt.app" if sys.platform == "darwin" else "CryoOpt"
        assert bundle == output / "dist" / expected
        assert notice_root == output / "notices"
        assert analysis_toc == output / "work/matched_runtime/Analysis-00.toc"
        events.append("python-audit")
        if audit_failure:
            raise ValueError("frozen Python notice gap")
        return {"status": "passed"}

    monkeypatch.setattr(build, "audit_frozen_python_notices", python_audit)
    monkeypatch.setattr(build, "matched_command", lambda *_: ["matched-build"])
    monkeypatch.setattr(
        "tools.desktop.build.subprocess.Popen",
        lambda *a, **k: SimpleNamespace(stdout=iter(()), wait=lambda: 0),
    )
    monkeypatch.setattr(
        build, "finalize_matched_bundle", lambda *_: events.append("matched-finalize")
    )
    monkeypatch.setattr(
        "tools.desktop.matched_notices.add_native_notices",
        lambda *_: events.append("native-notices"),
    )
    monkeypatch.setattr(build, "finalize_bundle", lambda *_: events.append("inventory"))
    if audit_failure:
        with pytest.raises(ValueError, match="frozen Python notice gap"):
            build.main()
        assert events == ["selected", "metadata", "notices", "python-audit"]
        return
    assert build.main() == 0
    assert events == [
        "selected",
        "metadata",
        "notices",
        "python-audit",
        "native-notices",
        "matched-finalize",
        "inventory",
    ]


def test_privacy_manifests_are_explicit_inputs(tmp_path: Path) -> None:
    context = _context(tmp_path)
    expected = []
    for name in ("QtCore", "QtGui", "QtWidgets"):
        relative = Path(f"PySide6/Qt/lib/{name}.framework/Versions/A/Resources")
        path = context.manifest.python_root / relative / "PrivacyInfo.xcprivacy"
        path.parent.mkdir(parents=True)
        path.write_text("privacy")
        expected.append((str(path), relative.as_posix()))
    assert matched_spec_inputs.privacy_data(context) == expected
    Path(expected[0][0]).unlink()
    with pytest.raises(ValueError, match="privacy manifest"):
        matched_spec_inputs.privacy_data(context)
