"""Build-driver routing collects, copies and rechecks notices around signing."""

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest
from tests.unit._qtbase_bundle_fixture import bundle_tree, selected_runtime, source_tree
from tools.desktop import build
from tools.desktop.matched_build import MatchedBuildInput
from tools.desktop.qtbase_notices import collect_qtbase_notices


def test_source_argument_requires_matched_selection_before_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "absent-output"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "build",
            "--output",
            str(output),
            "--qtbase-source",
            str(tmp_path / "source"),
        ],
    )
    revision = Mock()
    monkeypatch.setattr(build, "source_revision", revision)
    with pytest.raises(SystemExit) as caught:
        build.main()
    assert caught.value.code == 2
    revision.assert_not_called()
    assert not output.exists()


@pytest.mark.parametrize(
    "mode, child_status, failure",
    [
        ("supplied", 0, None),
        ("omitted", 0, None),
        ("ordinary", 0, None),
        ("supplied", 2, None),
        ("supplied", 0, "collect"),
        ("supplied", 0, "copy"),
        ("supplied", 0, "sign-mutation"),
    ],
)
def test_build_notice_order_and_failure_boundaries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    child_status: int,
    failure: str | None,
) -> None:
    from tools.desktop import matched_notices, qtbase_bundle_notices

    output = tmp_path / "build"
    source = source_tree(tmp_path / "qtbase")
    bundle = output / "dist/CryoOpt.app"
    arguments = ["build", "--source", str(tmp_path / "source"), "--output", str(output)]
    if mode != "ordinary":
        arguments.extend(("--qt-runtime-manifest", str(tmp_path / "selected.json")))
    if mode == "supplied":
        arguments.extend(("--qtbase-source", str(source)))
    monkeypatch.setattr(sys, "argv", arguments)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(
        build, "source_revision", lambda _: {"dirty": False, "revision": "test"}
    )
    monkeypatch.setattr(build, "snapshot_source", lambda *_: {})
    monkeypatch.setattr(build, "prepare_icon", lambda *_: None)
    monkeypatch.setattr(
        build, "prepare_matched_build", lambda _, out: selected_runtime(out)
    )
    monkeypatch.setattr(build, "select_build_runtime", lambda *_: {})
    monkeypatch.setattr(build, "environment_inventory", lambda: {"packages": {}})
    monkeypatch.setattr(build, "prepare_notices", lambda *_: ())
    monkeypatch.setattr(
        build, "audit_frozen_python_notices", lambda *_, **__: {"status": "passed"}
    )
    monkeypatch.setattr(build, "matched_command", lambda *_: ["matched-build"])
    monkeypatch.setattr(build, "build_command", lambda *_, windowed: ["ordinary-build"])
    monkeypatch.setattr(build, "build_environment", lambda *_: {})
    events: list[str] = []

    def collection(src: Path, destination: Path) -> dict[str, object]:
        events.append("collect")
        assert destination == output / "qtbase-notices"
        assert not (output / "notices").exists()
        if failure == "collect":
            raise PermissionError("collection denied")
        return collect_qtbase_notices(src, destination)

    def process(*_: Any, **__: Any) -> SimpleNamespace:
        events.append("build")
        bundle_tree(bundle)
        if failure == "copy":
            (output / "qtbase-notices/source/LICENSES/MIT.txt").write_bytes(b"changed")
        return SimpleNamespace(stdout=iter(()), wait=lambda: child_status)

    def native(*_: Any) -> None:
        events.append("native-notices")

    copy = qtbase_bundle_notices.add_qtbase_notices
    verify = qtbase_bundle_notices.verify_qtbase_notices

    def copying(
        bundle: Path, supplement: qtbase_bundle_notices.QtBaseSupplement | None
    ) -> None:
        if supplement is not None:
            events.append("copy")
        copy(bundle, supplement)

    def sign(bundle: Path, context: MatchedBuildInput) -> None:
        events.append("sign")
        target = bundle / "Contents/Resources/cryoopt-notices/qtbase"
        if mode == "supplied":
            assert (target / "association.json").is_file()
        else:
            assert not target.exists()
        if failure == "sign-mutation":
            (target / "source/LICENSES/MIT.txt").write_bytes(b"changed by signing")

    def checking(
        bundle: Path, supplement: qtbase_bundle_notices.QtBaseSupplement | None
    ) -> None:
        if supplement is not None:
            events.append("recheck")
        verify(bundle, supplement)

    monkeypatch.setattr(qtbase_bundle_notices, "collect_qtbase_notices", collection)
    monkeypatch.setattr(subprocess, "Popen", process)
    monkeypatch.setattr(matched_notices, "add_native_notices", native)
    monkeypatch.setattr(build, "add_qtbase_notices", copying)
    monkeypatch.setattr(
        build, "version_standard_bundle", lambda *_: events.append("standard-version")
    )
    monkeypatch.setattr(build, "finalize_matched_bundle", sign)
    monkeypatch.setattr(build, "verify_qtbase_notices", checking)
    monkeypatch.setattr(build, "finalize_bundle", lambda *_: events.append("inventory"))
    if failure:
        with pytest.raises((PermissionError, ValueError)):
            build.main()
        assert "inventory" not in events
        if failure in {"collect", "copy"}:
            assert "sign" not in events
        if failure == "collect":
            assert events == ["collect"]
        if failure == "sign-mutation":
            assert events[-2:] == ["sign", "recheck"]
        return
    assert build.main() == child_status
    if child_status:
        assert events == ["collect", "build"]
    elif mode == "supplied":
        assert events == [
            "collect",
            "build",
            "native-notices",
            "copy",
            "sign",
            "recheck",
            "inventory",
        ]
    elif mode == "omitted":
        assert events == ["build", "native-notices", "sign", "inventory"]
        record = json.loads((output / "qtbase-notices.json").read_bytes())
        assert record["status"] == "not_supplied"
    else:
        assert events == ["build", "native-notices", "standard-version", "inventory"]
        assert not (output / "qtbase-notices.json").exists()
