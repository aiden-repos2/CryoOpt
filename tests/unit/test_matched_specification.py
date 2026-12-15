"""Execute the real specification against a fake packager to check stage order."""

import json
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest
from tools.desktop import (
    frozen_runtime_audit,
    matched_build,
    matched_dependency_paths,
    matched_spec_inputs,
    pyinstaller_policy,
    qt_collection,
)

SPEC = Path(__file__).resolve().parents[2] / "tools/desktop/matched_runtime.spec"


@pytest.mark.parametrize("fault", [None, "hook-order", "collection", "bundle-audit"])
def test_spec_selects_before_hooks_and_audits_before_output_collection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fault: str | None,
) -> None:
    snapshot = tmp_path / "source"
    (snapshot / "src/cryoopt").mkdir(parents=True)
    (snapshot / "pyproject.toml").write_text('[project]\nversion = "0.1.0a1"\n')
    (snapshot / "src/cryoopt/version.py").write_text('__version__ = "0.1.0a1"\n')
    python_root = tmp_path / "runtime/python"
    context = SimpleNamespace(manifest=SimpleNamespace(python_root=python_root))
    events: list[str] = []
    monkeypatch.setattr(
        matched_spec_inputs,
        "spec_inputs",
        lambda _: (context, snapshot, tmp_path, ("pyside6",)),
    )
    monkeypatch.setattr(
        matched_spec_inputs,
        "privacy_data",
        lambda _: [("privacy-input", "privacy-output")],
    )

    def select(_: Any) -> dict[str, object]:
        events.append("selected")
        return {"selected": True}

    monkeypatch.setattr(matched_build, "select_build_runtime", select)
    hooks = ModuleType("PyInstaller.utils.hooks")
    hooks.collect_data_files = lambda name: [(name, name)]  # type: ignore[attr-defined]
    hooks.collect_submodules = lambda _: ["cryoopt.gui.app"]  # type: ignore[attr-defined]

    def metadata(name: str) -> list[tuple[str, str]]:
        assert events == ["selected", "discovery"]
        events.append("metadata")
        return [(name, name)]

    hooks.copy_metadata = metadata  # type: ignore[attr-defined]
    qt = ModuleType("PyInstaller.utils.hooks.qt")
    info = object()
    qt.pyside6_library_info = info  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "PyInstaller.utils.hooks", hooks)
    monkeypatch.setitem(sys.modules, "PyInstaller.utils.hooks.qt", qt)

    def discovery(selected: Any, value: Any) -> dict[str, object]:
        assert selected is context and value is info and events == ["selected"]
        events.append("discovery")
        return {"checked": True}

    monkeypatch.setattr(qt_collection, "verify_qt_discovery", discovery)
    early = str(snapshot / "tools/desktop/hooks/rthook_matched_qt.py")
    stock = str(tmp_path / "pyi_rth_pyside6.py")

    @contextmanager
    def preserve(selected: Any) -> Iterator[dict[str, object]]:
        assert selected is context and events[-1] == "metadata"
        events.append("layout-start")
        try:
            yield {"calls": 1}
        finally:
            events.append("layout-end")

    monkeypatch.setattr(matched_dependency_paths, "preserve_runtime_layout", preserve)

    def analysis(scripts: list[str], **options: Any) -> Any:
        assert events[-1] == "layout-start"
        events.append("analysis")
        assert options["pathex"] == [
            str(python_root),
            str(snapshot / "src"),
            str(snapshot),
        ]
        assert options["runtime_hooks"] == [early]
        assert options["excludes"] == list(pyinstaller_policy.PYINSTALLER_EXCLUDES)
        assert ("privacy-input", "privacy-output") in options["datas"]
        assert scripts == [str(snapshot / "tools/desktop/launcher.py")]
        runtime_scripts = [("early", early, "PYSOURCE"), ("stock", stock, "PYSOURCE")]
        if fault == "hook-order":
            runtime_scripts.reverse()
        return SimpleNamespace(
            pure=[("PySide6", "input.py", "PYMODULE")],
            scripts=runtime_scripts,
            binaries=[],
            datas=[],
        )

    def collection(
        selected: Any, binaries: Any, datas: Any, *, pure: Any
    ) -> dict[str, object]:
        assert selected is context and events[-1] == "layout-end"
        assert json.loads((tmp_path / "qt-dependency-layout.json").read_text()) == {
            "calls": 1
        }
        assert pure == [("PySide6", "input.py", "PYMODULE")]
        events.append("collection-audit")
        if fault == "collection":
            raise ValueError("collection audit failed")
        return {"checked": True}

    monkeypatch.setattr(qt_collection, "verify_qt_collection", collection)

    def pyz(_: Any) -> Any:
        assert (tmp_path / "qt-collection.json").is_file()
        events.append("pyz")
        return object()

    def exe(*_: Any, **options: Any) -> Any:
        assert options["console"] is False and options["target_arch"] == "arm64"
        events.append("exe")
        return object()

    def collect(*_: Any, **options: Any) -> Any:
        events.append("collect")
        return object()

    final_toc = [("Contents/Frameworks/PySide6/native", "native-input", "BINARY")]

    class Bundle:
        def __init__(self, *_: Any, **options: Any) -> None:
            assert options["bundle_identifier"] == "org.cryoopt.desktop"
            assert options["icon"] == str(
                snapshot / "src/cryoopt/resources/cryoopt.png"
            )
            assert options["version"] == "0.1.0"
            assert options["info_plist"] == {"CryoOptPackageVersion": "0.1.0a1"}
            result = self._process_bundle_toc([("original", "native-input", "BINARY")])
            assert result == final_toc
            assert (tmp_path / "qt-bundle-collection.json").is_file()
            events.append("bundle-copy")

        def _process_bundle_toc(self, toc: Any) -> Any:
            events.append("bundle-layout")
            return final_toc

    def audit(selected: Any, toc: Any) -> dict[str, object]:
        assert selected is context and toc == final_toc
        events.append("bundle-audit")
        if fault == "bundle-audit":
            raise ValueError("bundle audit failed")
        return {"checked": True}

    monkeypatch.setattr(frozen_runtime_audit, "audit_bundle_collection", audit)
    namespace = {
        "Analysis": analysis,
        "PYZ": pyz,
        "EXE": exe,
        "COLLECT": collect,
        "BUNDLE": Bundle,
    }
    if fault:
        with pytest.raises(ValueError):
            exec(compile(SPEC.read_text(), str(SPEC), "exec"), namespace)
        assert "bundle-copy" not in events
        if fault != "bundle-audit":
            assert "pyz" not in events and "collect" not in events
    else:
        exec(compile(SPEC.read_text(), str(SPEC), "exec"), namespace)
        assert events == [
            "selected",
            "discovery",
            "metadata",
            "layout-start",
            "analysis",
            "layout-end",
            "collection-audit",
            "pyz",
            "exe",
            "collect",
            "bundle-layout",
            "bundle-audit",
            "bundle-copy",
        ]
        assert json.loads((tmp_path / "qt-bundle-collection.json").read_text()) == {
            "checked": True
        }
