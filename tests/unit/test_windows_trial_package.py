"""Check source archive portability and integrity."""

import io
import json
import tarfile
import zipfile
from pathlib import Path

import pytest
from tools.windows import package_trial as trial

REVISION = "a" * 40


def _archive(files: dict[str, bytes], link: str | None = None) -> bytes:
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as archive:
        for name, payload in files.items():
            entry = tarfile.TarInfo(name)
            entry.size = len(payload)
            archive.addfile(entry, io.BytesIO(payload))
        if link:
            entry = tarfile.TarInfo(link)
            entry.type = tarfile.SYMTYPE
            entry.linkname = "outside"
            archive.addfile(entry)
    return stream.getvalue()


@pytest.fixture
def git_source(monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    files = {name: b"source\n" for name in trial.REQUIRED}
    files["MANIFEST.in"] = (
        "\n".join(f"exclude {name}" for name in sorted(trial.EXCLUDED)) + "\n"
    ).encode()
    files.update({name: b"Excluded file" for name in trial.EXCLUDED})
    files["tools/desktop/notices/INDEX.md"] = b"Retained provider notices\n"

    def git(source: Path, *args: str) -> bytes:
        if args[0] == "status":
            assert args == ("status", "--porcelain", "--untracked-files=no")
            return b""
        if args[0] == "rev-parse":
            return (REVISION + "\n").encode()
        assert args == ("archive", "--format=tar", REVISION)
        return _archive(files)

    monkeypatch.setattr(trial, "_git", git)
    return files


def test_trial_omits_unlicensed_figures_and_private_untracked_files(
    tmp_path: Path, git_source: dict[str, bytes]
) -> None:
    private = tmp_path / "docs/website/private.txt"
    private.parent.mkdir(parents=True)
    private.write_bytes(b"Not tracked and never included")
    output = tmp_path / "trial"
    manifest = trial.package_trial(tmp_path, output)
    archive_path = output / "CryoOpt-Windows-Trial.zip"
    with zipfile.ZipFile(archive_path) as archive:
        names = set(archive.namelist())
        assert not any("/out/" in name or name.endswith(".svg") for name in names)
        assert f"{trial.ROOT_NAME}/tools/desktop/notices/INDEX.md" in names
        assert (
            archive.read(f"{trial.ROOT_NAME}/SOURCE_REVISION.txt")
            == (REVISION + "\n").encode()
        )
        assert isinstance(manifest["files"], list)
        for record in manifest["files"]:
            data = archive.read(f"{trial.ROOT_NAME}/{record['path']}")
            assert len(data) == record["bytes"]
            if record["path"] in git_source:
                assert data == git_source[record["path"]]
        assert archive.testzip() is None
    assert json.loads((output / "manifest.json").read_text()) == manifest
    assert isinstance(manifest["archive"], dict)
    assert manifest["archive"]["bytes"] == archive_path.stat().st_size
    assert manifest["schema_version"] == 2
    assert private.read_bytes() == b"Not tracked and never included"


def test_archive_is_repeatable_and_existing_output_is_preserved(
    tmp_path: Path, git_source: dict[str, bytes]
) -> None:
    first, second = tmp_path / "one", tmp_path / "two"
    assert trial.package_trial(tmp_path, first) == trial.package_trial(tmp_path, second)
    assert (first / "CryoOpt-Windows-Trial.zip").read_bytes() == (
        second / "CryoOpt-Windows-Trial.zip"
    ).read_bytes()
    with pytest.raises(FileExistsError):
        trial.package_trial(tmp_path, first)


@pytest.mark.parametrize("reason", ("dirty", "missing_launcher", "changed_exclusions"))
def test_incomplete_or_uncommitted_input_publishes_no_trial(
    tmp_path: Path,
    git_source: dict[str, bytes],
    monkeypatch: pytest.MonkeyPatch,
    reason: str,
) -> None:
    if reason == "dirty":
        original = trial._git
        monkeypatch.setattr(
            trial,
            "_git",
            lambda source, *args: (
                b" M tracked.py\n" if args[0] == "status" else original(source, *args)
            ),
        )
    elif reason == "missing_launcher":
        del git_source["Run-Windows-Trial.cmd"]
    else:
        git_source["MANIFEST.in"] = b"exclude required.txt\n"
    output = tmp_path / "trial"
    with pytest.raises(ValueError):
        trial.package_trial(tmp_path, output)
    assert not output.exists()


@pytest.mark.parametrize("name", ("../escape", "C:/escape", ".git/config", "CON.txt"))
def test_nonportable_or_private_tracked_paths_are_rejected(
    tmp_path: Path, git_source: dict[str, bytes], name: str
) -> None:
    git_source[name] = b"Unexpected payload"
    with pytest.raises(ValueError, match="not portable"):
        trial.package_trial(tmp_path, tmp_path / "trial")
