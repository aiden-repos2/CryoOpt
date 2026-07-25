import json
import sys
from pathlib import Path

import pytest
from tests.unit._qt_entry_fixture import make_entry


@pytest.mark.parametrize("kind", ["app", "smoke", "recovery"])
def test_full_runtime_is_selected_and_checked_at_each_startup_boundary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    harness = make_entry(kind, tmp_path, monkeypatch)
    assert harness.events == []
    assert harness.run() == 0
    assert harness.checks == [(False, False), (True, False), (True, True)]
    positions = [
        harness.events.index(event)
        for event in (
            "prepare",
            "import:PySide6.QtCore",
            "import:PySide6.QtWidgets",
            "verify:base",
            "application",
            "verify:after_application",
            f"import:{kind}",
            "verify:desktop",
            f"construct:{kind}",
            "exec",
        )
    ]
    assert positions == sorted(positions)
    assert not any(
        event.startswith(("import:PySide6", "import:shiboken6"))
        for event in harness.events[: positions[0]]
    )
    if kind == "app":
        assert harness.events[-3:] == ["show", "recover", "exec"]
    else:
        name = "smoke.json" if kind == "smoke" else "recovered.json"
        assert json.loads((harness.output / name).read_text()) == {
            "status": "stub-complete"
        }


@pytest.mark.parametrize("kind", ["app", "smoke", "recovery"])
@pytest.mark.parametrize("phase", ["prepare", "base", "after_application", "desktop"])
def test_explicit_runtime_failure_never_constructs_a_window_or_workflow(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    kind: str,
    phase: str,
) -> None:
    harness = make_entry(kind, tmp_path, monkeypatch)
    harness.failure = phase
    assert harness.run() == 2
    assert "Qt runtime selection failed" in capsys.readouterr().err
    assert not any(event.startswith("construct:") for event in harness.events)
    assert "exec" not in harness.events
    if phase == "prepare":
        assert harness.events == ["prepare"]
    if phase in {"prepare", "base"}:
        assert "application" not in harness.events
        assert "quit" not in harness.events
        if kind == "smoke":
            assert not harness.output.exists()
    else:
        assert harness.events.count("application") == 1
        assert harness.events[-1] == "quit"
    if phase != "desktop":
        assert f"import:{kind}" not in harness.events
    for name in ("smoke.json", "recovered.json", "prepare-failure.json"):
        assert not (harness.output / name).exists()


@pytest.mark.parametrize("kind", ["app", "smoke", "recovery"])
def test_no_option_keeps_ordinary_startup_and_return_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    harness = make_entry(kind, tmp_path, monkeypatch)
    harness.exit_status = 7
    assert harness.run(full=False) == 7
    assert harness.checks == []
    assert "prepare" not in harness.events
    assert f"construct:{kind}" in harness.events
    assert harness.events[-1] == "exec"


@pytest.mark.parametrize("kind", ["app", "smoke"])
def test_explicit_runtime_preserves_the_requested_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    harness = make_entry(kind, tmp_path, monkeypatch)
    project = str(tmp_path / "existing project.cryodraft")
    assert harness.run(project=project) == 0
    if kind == "app":
        assert f"open:{project}" in harness.events
        assert "recover" not in harness.events
    else:
        assert harness.workflow_arguments[1:] == (harness.output, Path(project))


def test_cocoa_and_full_runtime_options_are_mutually_exclusive_before_qt_import(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    harness = make_entry("app", tmp_path, monkeypatch)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cryoopt-desktop",
            "--qt-runtime-manifest",
            str(harness.manifest),
            "--cocoa-plugin-manifest",
            str(tmp_path / "cocoa.json"),
        ],
    )
    assert harness.entry is not None
    with pytest.raises(SystemExit) as stopped:
        harness.entry.main()
    assert stopped.value.code == 2
    assert harness.events == []
    assert "not allowed with argument" in capsys.readouterr().err


def test_recovery_prepare_uses_the_same_full_runtime_checks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    harness = make_entry("recovery", tmp_path, monkeypatch)
    harness.recovery_phase = "prepare"
    for name in ("request.json", "project.json"):
        (harness.output / name).write_text("{}")
    assert harness.run() == 0
    assert harness.checks == [(False, False), (True, False), (True, True)]
    assert harness.workflow_arguments[2] == "prepare"
    assert harness.events.index("prepare") < harness.events.index(
        "import:PySide6.QtCore"
    )
    assert harness.events.index("verify:desktop") < harness.events.index(
        "construct:recovery"
    )


def test_invalid_recovery_request_stops_before_runtime_preparation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    harness = make_entry("recovery", tmp_path, monkeypatch)
    assert harness.entry is not None

    def invalid_request(directory: Path, token: str) -> None:
        raise ValueError("injected invalid disposable request")

    monkeypatch.setattr(harness.entry, "load_request", invalid_request)
    with pytest.raises(ValueError, match="invalid disposable request"):
        harness.run()
    assert harness.events == []


@pytest.mark.parametrize("kind", ["app", "smoke", "recovery"])
@pytest.mark.parametrize("full", [False, True])
@pytest.mark.parametrize("phase", ["base", "desktop"])
def test_binding_or_desktop_import_failure_stops_startup_cleanly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    kind: str,
    full: bool,
    phase: str,
) -> None:
    harness = make_entry(kind, tmp_path, monkeypatch)
    harness.import_failure = phase
    assert harness.run(full=full) == 2
    error = capsys.readouterr().err
    assert "Qt runtime selection failed" not in error
    assert ("prepare" in harness.events) is full
    assert not any(event.startswith("construct:") for event in harness.events)
    assert "exec" not in harness.events
    if phase == "base":
        assert (
            "Desktop support is optional" in error or "Desktop startup failed" in error
        )
        assert "application" not in harness.events
        assert "quit" not in harness.events
        assert harness.checks == []
        assert f"import:{kind}" not in harness.events
        if kind == "smoke":
            assert not harness.output.exists()
    else:
        assert (
            "Desktop startup failed: injected desktop dependency import failure"
            in error
        )
        assert harness.events.count("application") == 1
        assert harness.events[-1] == "quit"
        assert f"import:{kind}" in harness.events
        assert harness.checks == ([(False, False), (True, False)] if full else [])
    for name in ("smoke.json", "recovered.json", "prepare-failure.json"):
        assert not (harness.output / name).exists()
