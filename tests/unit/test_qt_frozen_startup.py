"""Mandatory early-hook state is cached only after complete frozen preparation."""

import runpy
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from tests.unit._qt_frozen_startup_fixture import frozen_runtime as frozen_runtime
from tests.unit._qt_runtime_bootstrap_fixture import RuntimeFixture
from tests.unit._qt_runtime_bootstrap_fixture import runtime_fixture as runtime_fixture

from cryoopt.gui import qt_runtime_bootstrap, qt_runtime_startup
from cryoopt.gui.qt_runtime_manifest import QtRuntimeError
from cryoopt.gui.qt_runtime_records import FROZEN_MANIFEST_RELATIVE

HOOK = Path(__file__).resolve().parents[2] / "tools/desktop/hooks/rthook_matched_qt.py"


def test_early_hook_prepares_before_stock_import_and_reuses_unchanged_selection(
    frozen_runtime: RuntimeFixture,
) -> None:
    events: list[str] = []
    original = qt_runtime_bootstrap.prepare_runtime

    def prepare(path: Path) -> qt_runtime_bootstrap.RuntimeSelection:
        events.append("early-prepare")
        assert not any(name in sys.modules for name in frozen_runtime.modules)
        return original(path)

    frozen_runtime.monkeypatch.setattr(qt_runtime_startup, "prepare_runtime", prepare)
    before = sys.path[:]
    runpy.run_path(str(HOOK))
    events.append("stock-binding-import")
    frozen_runtime.import_bindings()
    frozen_runtime.monkeypatch.setenv(
        "QT_PLUGIN_PATH", str(frozen_runtime.manifest.libraries.parent / "plugins")
    )
    selection = qt_runtime_startup.select_runtime(None)
    assert selection is not None
    assert (
        qt_runtime_startup.select_runtime(
            frozen_runtime.manifest.root / FROZEN_MANIFEST_RELATIVE
        )
        is selection
    )
    assert qt_runtime_startup.prepare_frozen_runtime() is selection
    assert events == ["early-prepare", "stock-binding-import"]
    assert sys.path == before


@pytest.mark.parametrize(
    "fault", ("missing", "parse", "source-layout", "changing", "override", "imported")
)
def test_failed_mandatory_preparation_never_leaves_a_selection_or_fallback(
    frozen_runtime: RuntimeFixture, fault: str
) -> None:
    path = frozen_runtime.manifest.root / FROZEN_MANIFEST_RELATIVE
    patch = frozen_runtime.monkeypatch
    original_path = sys.path[:]
    if fault == "missing":
        path.unlink()
    elif fault == "parse":

        def bad_record(path: Path) -> None:
            raise QtRuntimeError("invalid synthetic runtime")

        patch.setattr(qt_runtime_bootstrap, "load_runtime_manifest", bad_record)
    elif fault == "source-layout":
        frozen_runtime.manifest = replace(frozen_runtime.manifest, layout="source")
    elif fault == "changing":
        original = qt_runtime_bootstrap.prepare_runtime

        def changing(record: Path) -> qt_runtime_bootstrap.RuntimeSelection:
            selection = original(record)
            record.write_text('{"changed": true}\n')
            return selection

        patch.setattr(qt_runtime_startup, "prepare_runtime", changing)
    elif fault == "override":
        patch.setenv(
            "QT_PLUGIN_PATH", str(frozen_runtime.manifest.libraries.parent / "plugins")
        )
    else:
        frozen_runtime.import_bindings()
    with pytest.raises(QtRuntimeError):
        runpy.run_path(str(HOOK))
    assert qt_runtime_startup._prepared is None
    with pytest.raises(QtRuntimeError, match="not prepared"):
        qt_runtime_startup.select_runtime(None)
    assert sys.path == original_path


@pytest.mark.parametrize(
    "fault", ("missing", "changed", "alternate", "bundle", "extraction")
)
def test_cached_selection_rejects_changed_or_conflicting_identity(
    frozen_runtime: RuntimeFixture, fault: str
) -> None:
    selection = qt_runtime_startup.prepare_frozen_runtime()
    path = selection.manifest.root / FROZEN_MANIFEST_RELATIVE
    requested: Path | None = None
    if fault == "missing":
        path.unlink()
    elif fault == "changed":
        path.write_text('{"changed": true}\n')
    elif fault == "alternate":
        requested = path.with_name("alternate.json")
        requested.write_bytes(path.read_bytes())
    elif fault == "bundle":
        frozen_runtime.monkeypatch.setattr(
            sys, "executable", "/other/Contents/MacOS/CryoOpt"
        )
    else:
        frozen_runtime.monkeypatch.setattr(
            sys, "_MEIPASS", "/other/Contents/Frameworks"
        )
    with pytest.raises(QtRuntimeError):
        qt_runtime_startup.select_runtime(requested)


def test_cached_runtime_rejects_cocoa_only_override(
    frozen_runtime: RuntimeFixture,
) -> None:
    qt_runtime_startup.prepare_frozen_runtime()
    with pytest.raises(QtRuntimeError, match="cannot be combined"):
        qt_runtime_startup.select_runtime(None, cocoa_plugin_path=Path("cocoa.json"))


def test_uncached_frozen_explicit_selection_requires_the_early_hook(
    frozen_runtime: RuntimeFixture,
) -> None:
    assert qt_runtime_startup.select_runtime(None) is None
    with pytest.raises(QtRuntimeError, match="early runtime hook"):
        qt_runtime_startup.select_runtime(
            frozen_runtime.manifest.root / FROZEN_MANIFEST_RELATIVE
        )


def test_source_selection_and_ordinary_no_selection_keep_their_boundaries(
    runtime_fixture: RuntimeFixture,
) -> None:
    patch = runtime_fixture.monkeypatch
    patch.setattr(qt_runtime_startup, "_prepared", None)
    patch.setattr(qt_runtime_startup, "_frozen_required", False)
    assert qt_runtime_startup.select_runtime(None) is None
    assert (
        qt_runtime_startup.select_runtime(None, cocoa_plugin_path=Path("cocoa.json"))
        is None
    )
    with pytest.raises(QtRuntimeError, match="cannot be combined"):
        qt_runtime_startup.select_runtime(
            Path("runtime.json"), cocoa_plugin_path=Path("cocoa.json")
        )
    assert qt_runtime_startup.select_runtime(Path("runtime.json")) is not None
    assert qt_runtime_startup._prepared is None


@pytest.mark.parametrize("argument", ("--help", "--version"))
def test_mandatory_hook_rejects_missing_record_before_argument_dispatch(
    frozen_runtime: RuntimeFixture, argument: str
) -> None:
    (frozen_runtime.manifest.root / FROZEN_MANIFEST_RELATIVE).unlink()
    frozen_runtime.monkeypatch.setattr(sys, "argv", ["CryoOpt", argument])
    with pytest.raises(QtRuntimeError, match="mandatory bundled"):
        runpy.run_path(str(HOOK))


def test_oversized_or_linked_bundled_manifest_is_not_cached(
    frozen_runtime: RuntimeFixture,
) -> None:
    path = frozen_runtime.manifest.root / FROZEN_MANIFEST_RELATIVE
    path.write_bytes(b"x" * (128 * 1024 + 1))
    with pytest.raises(QtRuntimeError, match="size limit"):
        qt_runtime_startup.prepare_frozen_runtime()
    assert qt_runtime_startup._prepared is None
    path.unlink()
    target = path.with_name("external.json")
    target.write_text("{}")
    path.symlink_to(target)
    with pytest.raises(QtRuntimeError, match="canonical file"):
        qt_runtime_startup.prepare_frozen_runtime()


def test_old_root_level_record_cannot_replace_the_mandatory_resource_record(
    frozen_runtime: RuntimeFixture,
) -> None:
    root = frozen_runtime.manifest.root
    (root / FROZEN_MANIFEST_RELATIVE).rename(root / "qt-runtime.json")
    with pytest.raises(QtRuntimeError, match="mandatory bundled"):
        qt_runtime_startup.prepare_frozen_runtime()
    assert qt_runtime_startup._prepared is None
    with pytest.raises(QtRuntimeError, match="not prepared"):
        qt_runtime_startup.select_runtime(None)
