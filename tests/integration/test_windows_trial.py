"""Trial planning and failure handling can be checked without a Windows host."""

import json
import platform
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest
from tools.windows import run_trial, trial_results
from tools.windows.trial_commands import TrialStep, trial_steps
from tools.windows.trial_source import copy_source, source_files


@dataclass
class Outcome:
    pid: int = 123
    returncode: int = 0
    timed_out: bool = False
    group_exited_without_cleanup: bool = True


def test_command_plan_keeps_paths_as_individual_arguments(tmp_path: Path) -> None:
    source, output = tmp_path / "Source é space", tmp_path / "Results é space"
    steps = trial_steps(source, output, "python.exe")
    install = next(step for step in steps if step.name == "install")
    assert install.command[-1] == str(source) + "[desktop]"
    assert install.command.count("--editable") == 1
    desktop = next(step for step in steps if step.name == "source-desktop")
    assert desktop.command[-1] == str(output / "source-desktop")
    assert not any("shell" in argument for step in steps for argument in step.command)


def test_cli_only_has_no_desktop_or_build_dependencies(tmp_path: Path) -> None:
    steps = trial_steps(
        tmp_path / "source", tmp_path / "output", "python.exe", cli_only=True
    )
    assert [step.name for step in steps] == [
        "create-environment",
        "install",
        "dependency-check",
        "dependencies",
        "cli",
    ]
    assert steps[1].command[-1] == str(tmp_path / "source")


def test_build_plan_adds_only_declared_build_extras(tmp_path: Path) -> None:
    steps = trial_steps(
        tmp_path / "source",
        tmp_path / "output",
        "python.exe",
        build_bundle=True,
        offscreen=True,
        source_revision="a" * 40,
    )
    assert steps[1].command[-1].endswith("[desktop,desktop-build,dev]")
    notices = Path(__file__).resolve().parents[2] / "tools/desktop/notices"
    for package, folder in (("PySide6", notices), ("plotly", notices / "plotly")):
        version = json.loads((folder / "manifest.json").read_bytes())["version"]
        assert f"{package}=={version}" in steps[1].command
    wheel, install = steps[-5:-3]
    assert wheel.name == "build-wheel"
    assert "--wheel" in wheel.command
    assert wheel.command[-1] == str(tmp_path / "output/wheels")
    assert install.name == "install-wheel"
    assert "--no-index" in install.command and "--no-deps" in install.command
    assert "--force-reinstall" in install.command
    assert install.command[-3:] == ("--find-links", wheel.command[-1], "cryoopt")
    assert [step.name for step in steps][-3:] == ["build-bundle", "bundle", "recovery"]
    for step in steps[-2:]:
        assert step.command[-2:] == ("--qt-platform", "offscreen")
    assert steps[-3].command[-2:] == ("--source-revision", "a" * 40)
    with pytest.raises(ValueError, match="requires the desktop"):
        trial_steps(tmp_path, tmp_path, "python.exe", cli_only=True, build_bundle=True)


def test_trial_environment_preserves_windows_system_but_removes_overrides(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SYSTEMROOT", r"C:\Windows")
    monkeypatch.setenv("PYTHONPATH", "another project")
    monkeypatch.setenv("QTWEBENGINE_DISABLE_SANDBOX", "1")
    monkeypatch.setenv("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    environment = trial_results.environment_for(tmp_path, offscreen=False)
    assert environment["SYSTEMROOT"] == r"C:\Windows"
    assert "PYTHONPATH" not in environment
    assert "QTWEBENGINE_DISABLE_SANDBOX" not in environment
    assert "QTWEBENGINE_CHROMIUM_FLAGS" not in environment
    assert "QT_QPA_PLATFORM" not in environment
    assert environment["PYTHONUTF8"] == "1"
    assert (
        trial_results.environment_for(tmp_path, offscreen=True)["QT_QPA_PLATFORM"]
        == "offscreen"
    )


def test_host_guard_rejects_non_windows_before_setup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(trial_results, "os", SimpleNamespace(name="posix"))
    with pytest.raises(ValueError, match="Run this trial on Windows"):
        trial_results.validate_host()


def test_x64_process_on_arm_hint_is_not_accepted_as_native_windows_x64(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        trial_results,
        "os",
        SimpleNamespace(
            name="nt",
            environ={
                "PROCESSOR_ARCHITECTURE": "AMD64",
                "PROCESSOR_ARCHITEW6432": "ARM64",
            },
        ),
    )
    monkeypatch.setattr(
        trial_results, "sys", SimpleNamespace(version_info=(3, 12), maxsize=2**63 - 1)
    )
    monkeypatch.setattr(platform, "machine", lambda: "AMD64")
    with pytest.raises(ValueError, match="separate, unqualified"):
        trial_results.validate_host()


def test_architecture_hints_are_preserved_without_claiming_cpu_verification(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PROCESSOR_ARCHITECTURE", "AMD64")
    monkeypatch.setenv("PROCESSOR_ARCHITEW6432", "ARM64")
    record = trial_results.host_record()
    assert record["native_architecture_hint"] == "ARM64"
    assert record["PROCESSOR_ARCHITECTURE"] == "AMD64"
    assert "unconfirmed" in str(record["architecture_verification"])


def test_source_copy_preserves_notices_resources_and_excludes_caches(
    tmp_path: Path,
) -> None:
    source, target = tmp_path / "source", tmp_path / "copy"
    files = {
        "pyproject.toml": "[project]\nname='trial'\n",
        "LICENSE": "License",
        "src/cryoopt/resources/reference.json": "{}",
        "tools/desktop/notices/INDEX.md": "Notices",
        "tools/windows/run_trial.py": "pass",
        "tools/__pycache__/unused.pyc": "cache",
        "user-project.json": "private",
    }
    for name, content in files.items():
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    copied = copy_source(source, target)
    assert copied == source_files(target)
    assert (target / "tools/desktop/notices/INDEX.md").read_text() == "Notices"
    assert (target / "src/cryoopt/resources/reference.json").read_text() == "{}"
    assert not (target / "user-project.json").exists()
    assert not (target / "tools/__pycache__").exists()
    with pytest.raises(FileExistsError):
        copy_source(source, target)


def test_step_failure_stops_before_later_commands(tmp_path: Path) -> None:
    calls: list[list[str]] = []

    def run(command: list[str], *_args: object, **_kwargs: object) -> Outcome:
        calls.append(command)
        return Outcome(returncode=1)

    steps = (TrialStep("first", ("one",), 1), TrialStep("later", ("two",), 1))
    passed, records = run_trial.execute_steps(steps, tmp_path, tmp_path, {}, run)
    assert not passed
    assert calls == [["one"]]
    assert records[0]["returncode"] == 1
    assert records[0]["status"] == "failed"


def test_success_exit_does_not_hide_failed_or_missing_report(tmp_path: Path) -> None:
    report = tmp_path / "child.json"
    steps = (TrialStep("child", ("one",), 1, report),)

    def run(*_args: object, **_kwargs: object) -> Outcome:
        return Outcome()

    passed, records = run_trial.execute_steps(steps, tmp_path, tmp_path, {}, run)
    assert not passed
    assert "FileNotFoundError" in str(records[0]["error"])
    report.write_text('{"status": "failed"}')
    passed, records = run_trial.execute_steps(steps, tmp_path, tmp_path, {}, run)
    assert not passed
    assert records[0]["status"] == "failed"


def test_timeout_or_descendant_cleanup_is_not_a_pass(tmp_path: Path) -> None:
    steps = (TrialStep("child", ("one",), 1),)
    for result in (
        Outcome(timed_out=True),
        Outcome(group_exited_without_cleanup=False),
    ):
        passed, _ = run_trial.execute_steps(
            steps,
            tmp_path,
            tmp_path,
            {},
            lambda *_args, result=result, **_kwargs: result,
        )
        assert not passed


def test_dry_run_never_installs_or_creates_results(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "new results"
    assert run_trial.main(["--output", str(output), "--dry-run"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["execution"] == "not performed"
    assert not output.exists()


def test_existing_results_are_preserved(tmp_path: Path) -> None:
    marker = tmp_path / "earlier.txt"
    marker.write_text("preserve")
    with pytest.raises(SystemExit) as result:
        run_trial.main(["--output", str(tmp_path), "--dry-run"])
    assert result.value.code == 2
    assert marker.read_text() == "preserve"


def test_source_revision_marker_is_validated(tmp_path: Path) -> None:
    marker = tmp_path / "SOURCE_REVISION.txt"
    marker.write_text("b" * 40 + "\n")
    assert trial_results.revision_from(tmp_path, None) == "b" * 40
    marker.write_text("not a revision")
    with pytest.raises(ValueError, match="commit hash"):
        trial_results.revision_from(tmp_path, None)


@pytest.mark.skipif(not shutil.which("git"), reason="Git checkout required")
def test_bundle_dry_run_uses_checkout_revision_before_copying_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def git(*args: str) -> str:
        return subprocess.check_output(["git", *args], cwd=tmp_path, text=True).strip()

    git("init", "-q")
    git(
        "-c",
        "user.name=Trial",
        "-c",
        "user.email=trial@example.invalid",
        "commit",
        "--no-gpg-sign",
        "--allow-empty",
        "-qm",
        "Trial",
    )
    revision = git("rev-parse", "HEAD")
    monkeypatch.setattr(run_trial, "ROOT", tmp_path)
    assert run_trial.main(["--build-bundle", "--dry-run"]) == 0
    steps = json.loads(capsys.readouterr().out)["steps"]
    for name in ("cli", "build-bundle"):
        command = next(step["command"] for step in steps if step["name"] == name)
        assert command[-2:] == ["--source-revision", revision]
    assert trial_results.revision_from(tmp_path, "c" * 40) == "c" * 40
    archive = tmp_path / "archive"
    archive.mkdir()
    assert trial_results.revision_from(archive, None) is None


def test_launchers_use_private_environment_and_manual_answers_stay_blank(
    tmp_path: Path,
) -> None:
    trial_results.write_launchers(tmp_path, desktop=True)
    launcher = (tmp_path / "launch-desktop.cmd").read_text()
    assert '"%~dp0environment\\Scripts\\python.exe"' in launcher
    assert "-m cryoopt.gui.app" in launcher
    assert "[ ]" in (tmp_path / "manual-checklist.txt").read_text()
    with pytest.raises(FileExistsError):
        trial_results.write_launchers(tmp_path, desktop=True)
