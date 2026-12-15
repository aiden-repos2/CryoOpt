"""Matched macOS native notices are copied into resources before final signing."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import Mock

import pytest
from tools.desktop import build, matched_notices
from tools.desktop.matched_build import MatchedBuildInput


@pytest.fixture
def bundle(tmp_path: Path) -> Path:
    bundle = tmp_path / "CryoOpt.app"
    (bundle / "Contents/Resources/cryoopt-notices").mkdir(parents=True)
    (bundle / "Contents/Resources/cryoopt-notices/existing.txt").write_bytes(b"keep")
    return bundle


def _collect(bundle: Path, toc: Path, destination: Path) -> dict[str, object]:
    destination.mkdir(parents=True)
    (destination / "inventory.json").write_text(json.dumps({"status": "partial"}))
    (destination / "packages").mkdir()
    (destination / "packages/LICENSE").write_bytes(b"native notice")
    return {"status": "partial"}


def test_copy_uses_build_analysis_and_bundle_resources(
    bundle: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "build"
    collector = Mock(side_effect=_collect)
    monkeypatch.setattr(matched_notices, "collect_macos_native_notices", collector)
    matched_notices.add_native_notices(bundle, output)
    staged = output / "notices/native-macos"
    target = bundle / "Contents/Resources/cryoopt-notices/native-macos"
    collector.assert_called_once_with(
        bundle, output / "work/matched_runtime/Analysis-00.toc", staged
    )
    assert (target / "inventory.json").read_bytes() == (
        staged / "inventory.json"
    ).read_bytes()
    assert (target / "packages/LICENSE").read_bytes() == b"native notice"
    assert (staged / "packages/LICENSE").read_bytes() == b"native notice"
    assert (target.parent / "existing.txt").read_bytes() == b"keep"
    assert not (bundle / "Contents/cryoopt-notices").exists()


@pytest.mark.parametrize("kind", ["directory", "file", "dangling-link"])
def test_existing_bundle_destination_is_never_replaced(
    bundle: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    target = bundle / "Contents/Resources/cryoopt-notices/native-macos"
    if kind == "directory":
        target.mkdir()
        (target / "sentinel").write_bytes(b"keep")
    elif kind == "file":
        target.write_bytes(b"keep")
    else:
        target.symlink_to("missing", target_is_directory=True)
    collector = Mock()
    monkeypatch.setattr(matched_notices, "collect_macos_native_notices", collector)
    with pytest.raises(FileExistsError, match="already exist"):
        matched_notices.add_native_notices(bundle, tmp_path / "build")
    collector.assert_not_called()
    if kind == "directory":
        assert (target / "sentinel").read_bytes() == b"keep"
        assert list(target.iterdir()) == [target / "sentinel"]
    elif kind == "file":
        assert target.read_bytes() == b"keep"
    else:
        assert target.readlink() == Path("missing")


@pytest.mark.parametrize("kind", ["missing", "linked"])
def test_missing_or_aliased_resources_fail_before_collection(
    bundle: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    parent = bundle / "Contents/Resources/cryoopt-notices"
    parent.rename(tmp_path / "outside-notices")
    if kind == "linked":
        parent.symlink_to(tmp_path / "outside-notices", target_is_directory=True)
    collector = Mock()
    monkeypatch.setattr(matched_notices, "collect_macos_native_notices", collector)
    with pytest.raises(ValueError, match="real bundle notice"):
        matched_notices.add_native_notices(bundle, tmp_path / "build")
    collector.assert_not_called()
    assert (tmp_path / "outside-notices/existing.txt").read_bytes() == b"keep"


def test_existing_staged_notices_leave_bundle_untouched(
    bundle: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "build"
    staged = output / "notices/native-macos"
    staged.mkdir(parents=True)
    (staged / "sentinel").write_bytes(b"keep staged evidence")
    monkeypatch.setattr(matched_notices, "collect_macos_native_notices", _collect)
    with pytest.raises(FileExistsError):
        matched_notices.add_native_notices(bundle, output)
    assert (staged / "sentinel").read_bytes() == b"keep staged evidence"
    assert not (bundle / "Contents/Resources/cryoopt-notices/native-macos").exists()


@pytest.mark.parametrize(
    "matched, child_status, notice_failure",
    [(True, 0, False), (False, 0, False), (True, 2, False), (True, 0, True)],
)
def test_build_copies_notices_before_final_signature_and_inventory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    matched: bool,
    child_status: int,
    notice_failure: bool,
) -> None:
    output = tmp_path / "build"
    bundle = output / "dist/CryoOpt.app"
    target = bundle / "Contents/Resources/cryoopt-notices/native-macos"
    context = cast(
        MatchedBuildInput,
        SimpleNamespace(
            manifest_path=output / "runtime/qt-runtime.json",
            manifest=SimpleNamespace(python_root=output / "runtime/python"),
        ),
    )
    arguments = ["build", "--source", str(tmp_path / "source"), "--output", str(output)]
    if matched:
        arguments.extend(("--qt-runtime-manifest", str(tmp_path / "input.json")))
    monkeypatch.setattr(sys, "argv", arguments)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(
        build, "source_revision", lambda _: {"dirty": False, "revision": "test"}
    )
    monkeypatch.setattr(build, "snapshot_source", lambda *_: {})
    monkeypatch.setattr(build, "prepare_icon", lambda *_: None)
    monkeypatch.setattr(build, "prepare_matched_build", lambda *_: context)
    monkeypatch.setattr(build, "select_build_runtime", lambda *_: {})
    monkeypatch.setattr(build, "environment_inventory", lambda: {"packages": {}})
    monkeypatch.setattr(build, "prepare_notices", lambda *_: ())
    monkeypatch.setattr(
        build, "audit_frozen_python_notices", lambda *_, **__: {"status": "passed"}
    )
    monkeypatch.setattr(build, "matched_command", lambda *_: ["matched-build"])
    monkeypatch.setattr(build, "build_command", lambda *_: ["ordinary-build"])
    monkeypatch.setattr(build, "build_environment", lambda *_: {})
    events: list[str] = []

    def process(*_: Any, **__: Any) -> SimpleNamespace:
        target.parent.mkdir(parents=True)
        (target.parent / "existing.txt").write_bytes(b"keep")
        events.append("collected")
        return SimpleNamespace(stdout=iter(()), wait=lambda: child_status)

    def notices(bundle_path: Path, toc: Path, destination: Path) -> dict[str, object]:
        assert events == ["collected"]
        assert bundle_path == bundle
        assert toc == output / "work/matched_runtime/Analysis-00.toc"
        assert not target.exists()
        events.append("native-notices")
        if notice_failure:
            raise RuntimeError("notice collection failed")
        return _collect(bundle_path, toc, destination)

    def sign(bundle_path: Path, selected: MatchedBuildInput) -> None:
        assert bundle_path == bundle and selected is context
        assert events == ["collected", "native-notices"]
        assert (target / "packages/LICENSE").read_bytes() == b"native notice"
        assert (target / "inventory.json").is_file()
        assert (target.parent / "existing.txt").read_bytes() == b"keep"
        events.append("final-signature")

    def inventory(*_: Any) -> None:
        assert events[-1] == ("final-signature" if matched else "standard-version")
        events.append("inventory")

    monkeypatch.setattr("tools.desktop.build.subprocess.Popen", process)
    monkeypatch.setattr(matched_notices, "collect_macos_native_notices", notices)
    monkeypatch.setattr(
        build, "version_standard_bundle", lambda *_: events.append("standard-version")
    )
    monkeypatch.setattr(build, "finalize_matched_bundle", sign)
    monkeypatch.setattr(build, "finalize_bundle", inventory)
    if notice_failure:
        with pytest.raises(RuntimeError, match="notice collection failed"):
            build.main()
        assert events == ["collected", "native-notices"]
        assert bundle.is_dir() and not target.exists()
        return
    assert build.main() == child_status
    expected = ["collected"]
    if child_status == 0:
        expected.extend(
            ["native-notices", "final-signature"] if matched else ["standard-version"]
        )
        expected.append("inventory")
    assert events == expected
    if not matched or child_status:
        assert not target.exists()


def test_collection_failure_preserves_partial_evidence_and_bundle(
    bundle: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "build"

    def failed(bundle_path: Path, toc: Path, destination: Path) -> dict[str, object]:
        _collect(bundle_path, toc, destination)
        raise RuntimeError("source changed")

    monkeypatch.setattr(matched_notices, "collect_macos_native_notices", failed)
    with pytest.raises(RuntimeError, match="source changed"):
        matched_notices.add_native_notices(bundle, output)
    assert (output / "notices/native-macos/inventory.json").is_file()
    assert not (bundle / "Contents/Resources/cryoopt-notices/native-macos").exists()
    assert (
        bundle / "Contents/Resources/cryoopt-notices/existing.txt"
    ).read_bytes() == b"keep"
