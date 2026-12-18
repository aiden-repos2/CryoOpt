import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
from tests.unit._desktop_workspace_fixture import LAUNCHER
from tests.unit._desktop_workspace_fixture import owned_workspace as owned_workspace
from tools.desktop import verify_bundle
from tools.desktop.build_inventory import file_hash
from tools.desktop.process_groups import ProcessExit

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.contracts.run import AnalysisRun
from cryoopt.io.project_json import canonical_project_json
from cryoopt.io.run_json import analysis_run_json


@pytest.fixture
def recorded_run(reference_bytes: bytes) -> AnalysisRun:
    run = analyze_project_bytes(reference_bytes)
    assert isinstance(run, AnalysisRun)
    return run


def _bundle(directory: Path, payload: bytes) -> Path:
    directory.mkdir()
    executable = directory / LAUNCHER
    executable.write_bytes(payload)
    executable.chmod(0o700)
    return directory


def _record(output: Path, run: AnalysisRun, project: Path | None) -> None:
    output.mkdir()
    (output / "saved-project.json").write_bytes(
        canonical_project_json(run.input.source_project_snapshot)
    )
    (output / "analysis-run.json").write_bytes(analysis_run_json(run))
    details: dict[str, object] = {
        "status": "passed",
        "frozen": True,
        "result_fingerprint": run.result_fingerprint,
        "packages": {"cryoopt": run.engine.package_version},
    }
    if project is not None:
        details.update(
            existing_project_supplied=True,
            source_project_unchanged=True,
            input_project_path=str(project),
            opened_project_path=str(project),
            input_project_hash=file_hash(project),
            opened_project_hash=file_hash(project),
        )
    (output / "smoke.json").write_text(json.dumps(details))


@pytest.mark.parametrize("same_bundle", (False, True))
def test_replacement_reopens_and_preserves_old_saved_project(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    recorded_run: AnalysisRun,
    same_bundle: bool,
) -> None:
    previous = _bundle(tmp_path / "previous", b"old bundle")
    current = _bundle(tmp_path / "current", b"old bundle" if same_bundle else b"new")
    output = tmp_path / "verification"
    projects: list[Path | None] = []

    def smoke(
        bundle: Path,
        destination: Path,
        workspace: Path,
        platform: str | None,
        *,
        project: Path | None = None,
    ) -> int:
        projects.append(project)
        _record(destination, recorded_run, project)
        return 0

    monkeypatch.setattr(verify_bundle, "smoke", smoke)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "verify",
            "--bundle",
            str(current),
            "--upgrade-from",
            str(previous),
            "--output",
            str(output),
        ],
    )
    assert verify_bundle.main() == 0
    prior_file = output / "before-upgrade/saved-project.json"
    assert projects == [None, prior_file]
    assert prior_file.read_bytes() == canonical_project_json(
        recorded_run.input.source_project_snapshot
    )
    report = json.loads((output / "verification.json").read_text())
    assert report["previous_project_path"] == str(prior_file)
    assert report["previous_project_hash"] == file_hash(prior_file)
    assert report["previous_project_unchanged"] is True
    assert report["previous_installed_copy_matches"] is True
    assert report["previous_project_reopened"] is True
    assert report["scientific_result_preserved"] is True
    assert report["temporary_install_cleaned"] is True
    assert report["removed_from_install_path"] is True
    assert "not a version upgrade" in report["upgrade"]
    assert (
        "same-build reinstall" if same_bundle else "same package version"
    ) in report["upgrade"]
    assert (previous / LAUNCHER).read_bytes() == b"old bundle"


@pytest.mark.parametrize(
    "failure",
    (
        "missing-prior-run",
        "malformed-prior-run",
        "missing-prior-project",
        "failed-prior-smoke",
        "wrong-opened-path",
        "wrong-opened-hash",
        "source-changed",
        "failed-new-process",
        "tampered-new-result",
    ),
)
def test_invalid_replacement_evidence_fails_without_claiming_reopen(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    recorded_run: AnalysisRun,
    failure: str,
) -> None:
    previous = _bundle(tmp_path / "previous", b"old")
    current = _bundle(tmp_path / "current", b"new")
    output = tmp_path / "verification"
    calls: list[Path] = []

    def smoke(
        bundle: Path,
        destination: Path,
        workspace: Path,
        platform: str | None,
        *,
        project: Path | None = None,
    ) -> int:
        calls.append(destination)
        _record(destination, recorded_run, project)
        if project is None:
            if failure == "missing-prior-run":
                (destination / "analysis-run.json").unlink()
            elif failure == "malformed-prior-run":
                (destination / "analysis-run.json").write_bytes(b"{broken")
            elif failure == "missing-prior-project":
                (destination / "saved-project.json").unlink()
            elif failure == "failed-prior-smoke":
                return 1
        else:
            path = destination / "smoke.json"
            details = json.loads(path.read_text())
            if failure == "wrong-opened-path":
                details["opened_project_path"] = str(destination / "fresh.json")
            elif failure == "wrong-opened-hash":
                details["opened_project_hash"] = "sha256:" + "0" * 64
            elif failure == "source-changed":
                project.write_bytes(project.read_bytes() + b" ")
            elif failure == "failed-new-process":
                return 3
            elif failure == "tampered-new-result":
                result = destination / "analysis-run.json"
                payload = json.loads(result.read_text())
                payload["result_fingerprint"] = "sha256:" + "0" * 64
                result.write_text(json.dumps(payload))
            path.write_text(json.dumps(details))
        return 0

    monkeypatch.setattr(verify_bundle, "smoke", smoke)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "verify",
            "--bundle",
            str(current),
            "--upgrade-from",
            str(previous),
            "--output",
            str(output),
        ],
    )
    assert verify_bundle.main() != 0
    report = json.loads((output / "verification.json").read_text())
    assert report["status"] == "failed"
    assert report.get("previous_project_reopened") is not True
    assert report["temporary_install_cleaned"] is False
    assert report["workspace_retained"] is True
    assert Path(report["workspace"]).is_dir()
    prior_file = output / "before-upgrade/saved-project.json"
    if failure != "missing-prior-project":
        expected = canonical_project_json(recorded_run.input.source_project_snapshot)
        assert prior_file.read_bytes() == expected + (
            b" " if failure == "source-changed" else b""
        )
    if failure.startswith(("missing-prior", "malformed-prior", "failed-prior")):
        assert len(calls) == 1


def test_no_replacement_keeps_normal_smoke_input(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    recorded_run: AnalysisRun,
) -> None:
    bundle = _bundle(tmp_path / "bundle", b"app")
    output = tmp_path / "verification"

    def smoke(
        bundle: Path,
        destination: Path,
        workspace: Path,
        platform: str | None,
        *,
        project: Path | None = None,
    ) -> int:
        assert project is None
        _record(destination, recorded_run, None)
        return 0

    monkeypatch.setattr(verify_bundle, "smoke", smoke)
    monkeypatch.setattr(
        sys, "argv", ["verify", "--bundle", str(bundle), "--output", str(output)]
    )
    assert verify_bundle.main() == 0
    assert (
        json.loads((output / "verification.json").read_text())["upgrade"]
        == "not tested"
    )


def test_smoke_forwards_exact_existing_project_path_without_launching(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bundle = _bundle(tmp_path / "bundle", b"not executed")
    project = tmp_path / "old saved project.json"
    process = Mock(return_value=ProcessExit(321, 0))
    monkeypatch.setattr(verify_bundle, "run_owned_process", process)
    assert (
        verify_bundle.smoke(
            bundle, tmp_path / "smoke", tmp_path, "offscreen", project=project
        )
        == 0
    )
    assert process.call_args.args[0][-2:] == ["--project", str(project)]
    assert not project.exists()


def test_version_change_label_does_not_claim_schema_migration() -> None:
    assert verify_bundle._replacement_label(False, "0.1.0", "0.2.0") == (
        "different-version bundle replacement (0.1.0 -> 0.2.0); "
        "no schema migration claimed"
    )


def test_changed_scientific_result_is_not_accepted_as_a_reopen(
    tmp_path: Path,
    reference_bytes: bytes,
    recorded_run: AnalysisRun,
) -> None:
    altered = json.loads(reference_bytes)
    altered["scenarios"][0]["system"]["heat_sources"][0]["power"]["value"] *= 2
    previous = analyze_project_bytes(json.dumps(altered).encode())
    assert isinstance(previous, AnalysisRun)
    assert previous.result_fingerprint != recorded_run.result_fingerprint
    project = tmp_path / "saved-project.json"
    project.write_bytes(
        canonical_project_json(recorded_run.input.source_project_snapshot)
    )
    output = tmp_path / "new-smoke"
    _record(output, recorded_run, project)
    details = json.loads((output / "smoke.json").read_text())
    with pytest.raises(ValueError, match="input or scientific result"):
        verify_bundle._verify_reopened(
            project, file_hash(project), previous, details, recorded_run
        )
