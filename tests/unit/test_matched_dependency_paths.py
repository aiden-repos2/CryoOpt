"""The private prefix adapter is scoped, observed, and never loads real Qt."""

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any, cast

import pytest
from tools.desktop import matched_dependency_paths as adapter
from tools.desktop.matched_build import MatchedBuildInput

from cryoopt.gui.qt_runtime_records import QtRuntimeError


@dataclass
class Fixture:
    context: MatchedBuildInput
    module: ModuleType
    packager: ModuleType
    original: Any
    paths: list[Path]
    verified: list[MatchedBuildInput]

    def call(self) -> list[Path]:
        return cast(list[Path], getattr(self.module, adapter._HELPER)())


@pytest.fixture
def fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Fixture:
    root = tmp_path / "build/runtime/python"
    root.mkdir(parents=True)
    context = cast(
        MatchedBuildInput,
        SimpleNamespace(manifest=SimpleNamespace(root=root.parent, python_root=root)),
    )
    paths = [Path("/installed/site-packages"), Path("/installed/deeper/site-packages")]

    def original() -> list[Path]:
        return paths[:]

    packager = ModuleType("PyInstaller")
    packager.__version__ = "6.22.2"  # type: ignore[attr-defined]
    module = ModuleType("PyInstaller.depend.bindepend")
    setattr(module, adapter._HELPER, original)
    for name, value in (
        ("PyInstaller", packager),
        ("PyInstaller.depend", ModuleType("PyInstaller.depend")),
        ("PyInstaller.depend.bindepend", module),
    ):
        monkeypatch.setitem(sys.modules, name, value)
    verified: list[MatchedBuildInput] = []
    monkeypatch.setattr(
        adapter, "verify_build_input", lambda context: verified.append(context)
    )
    return Fixture(context, module, packager, original, paths, verified)


def test_adds_only_selected_prefix_deduplicates_and_records_every_call(
    fixture: Fixture,
) -> None:
    root = fixture.context.manifest.python_root
    fixture.paths += [root, fixture.paths[0]]
    original_paths = fixture.paths[:]
    with adapter.preserve_runtime_layout(fixture.context) as record:
        assert record["calls"] == 0 and record["prefixes"] == []
        first = fixture.call()
        expected = sorted(
            dict.fromkeys(original_paths),
            key=lambda path: len(path.parents),
            reverse=True,
        )
        assert first == expected and first.count(root) == 1
        fixture.paths.append(root / "more-specific")
        second = fixture.call()
        assert second[0] == root / "more-specific"
        assert set(second) == {*fixture.paths, root}
    assert fixture.verified == [fixture.context]
    assert getattr(fixture.module, adapter._HELPER) is fixture.original
    assert record == {
        "selected_root": str(root),
        "version": "6.22.2",
        "calls": 2,
        "prefixes": [[str(path) for path in first], [str(path) for path in second]],
    }
    assert json.loads(json.dumps(record)) == record
    assert fixture.paths == [*original_paths, root / "more-specific"]


def test_preserves_private_framework_and_unrelated_installed_destinations(
    fixture: Fixture,
) -> None:
    root = fixture.context.manifest.python_root
    relative = Path("PySide6/Qt/lib/QtCore.framework/Versions/A/QtCore")
    cases = (
        (root / relative, relative),
        (
            Path("/installed/site-packages/other/native.dylib"),
            Path("other/native.dylib"),
        ),
        (Path("/unrelated/native.dylib"), Path("native.dylib")),
    )
    with adapter.preserve_runtime_layout(fixture.context):
        prefixes = fixture.call()
        for source, expected in cases:
            destination = next(
                (
                    source.relative_to(path)
                    for path in prefixes
                    if path in source.parents
                ),
                Path(source.name),
            )
            assert destination == expected


def test_unused_adapter_refuses_acceptance_and_restores_helper(
    fixture: Fixture,
) -> None:
    with (
        pytest.raises(QtRuntimeError, match="unused"),
        adapter.preserve_runtime_layout(fixture.context) as record,
    ):
        pass
    assert record["calls"] == 0
    assert getattr(fixture.module, adapter._HELPER) is fixture.original


@pytest.mark.parametrize("called", (False, True))
def test_analysis_failure_propagates_unchanged_and_restores_helper(
    fixture: Fixture, called: bool
) -> None:
    original_error = PermissionError("analysis denied")
    with (
        pytest.raises(PermissionError) as caught,
        adapter.preserve_runtime_layout(fixture.context) as record,
    ):
        if called:
            fixture.call()
        raise original_error
    assert caught.value is original_error
    assert record["calls"] == int(called)
    assert getattr(fixture.module, adapter._HELPER) is fixture.original


@pytest.mark.parametrize("version", ("6.22.1", "6.23.0", "6.22.2.dev1", None))
def test_unsupported_packager_version_never_installs_adapter(
    fixture: Fixture, version: str | None
) -> None:
    fixture.packager.__version__ = version  # type: ignore[attr-defined]
    with (
        pytest.raises(QtRuntimeError, match=r"6\.22\.2"),
        adapter.preserve_runtime_layout(fixture.context),
    ):
        pytest.fail("unsupported packager must not enter Analysis")
    assert getattr(fixture.module, adapter._HELPER) is fixture.original


@pytest.mark.parametrize("bad", (None, [], "helper"))
def test_missing_or_noncallable_helper_is_rejected(fixture: Fixture, bad: Any) -> None:
    setattr(fixture.module, adapter._HELPER, bad)
    with (
        pytest.raises(QtRuntimeError, match="prefix helper"),
        adapter.preserve_runtime_layout(fixture.context),
    ):
        pytest.fail("invalid helper must not enter Analysis")
    assert getattr(fixture.module, adapter._HELPER) is bad


@pytest.mark.parametrize("result", (["/installed"], (Path("/installed"),), None))
def test_changed_helper_result_is_rejected_and_original_restored(
    fixture: Fixture, result: Any
) -> None:
    def original() -> Any:
        return result

    setattr(fixture.module, adapter._HELPER, original)
    with (
        pytest.raises(QtRuntimeError, match="prefix result"),
        adapter.preserve_runtime_layout(fixture.context) as record,
    ):
        fixture.call()
    assert record["calls"] == 1 and record["prefixes"] == []
    assert getattr(fixture.module, adapter._HELPER) is original


def test_nested_adapter_cannot_replace_active_selection(fixture: Fixture) -> None:
    with adapter.preserve_runtime_layout(fixture.context) as record:
        installed = getattr(fixture.module, adapter._HELPER)
        with (
            pytest.raises(QtRuntimeError, match="already adapted"),
            adapter.preserve_runtime_layout(fixture.context),
        ):
            pytest.fail("nested adapter cannot enter")
        assert getattr(fixture.module, adapter._HELPER) is installed
        fixture.call()
    assert record["calls"] == 1
    assert getattr(fixture.module, adapter._HELPER) is fixture.original


def test_unverified_input_cannot_install_adapter(
    fixture: Fixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    original_error = QtRuntimeError("changed source inventory")

    def failed(_: Any) -> None:
        raise original_error

    monkeypatch.setattr(adapter, "verify_build_input", failed)
    with (
        pytest.raises(QtRuntimeError) as caught,
        adapter.preserve_runtime_layout(fixture.context),
    ):
        pytest.fail("unverified input cannot enter")
    assert caught.value is original_error
    assert getattr(fixture.module, adapter._HELPER) is fixture.original


@pytest.mark.parametrize("fault", ("alias", "missing", "other"))
def test_only_the_canonical_copied_python_root_can_be_added(
    fixture: Fixture, tmp_path: Path, fault: str
) -> None:
    root = fixture.context.manifest.python_root
    if fault == "alias":
        real = root.with_name("actual")
        root.rename(real)
        root.symlink_to(real)
    elif fault == "missing":
        root.rmdir()
    else:
        fixture.context.manifest.python_root = tmp_path  # type: ignore[misc]
    with (
        pytest.raises(QtRuntimeError, match="copied Python root"),
        adapter.preserve_runtime_layout(fixture.context),
    ):
        pytest.fail("invalid prefix cannot enter")
    assert getattr(fixture.module, adapter._HELPER) is fixture.original
