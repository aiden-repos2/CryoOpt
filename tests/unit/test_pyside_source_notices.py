import hashlib
import io
import json
import shutil
import tarfile
from importlib import metadata
from pathlib import Path

import pytest
from tools.desktop import build
from tools.desktop import pyside_source_notices as source_notices

ROOT = Path(__file__).resolve().parents[2]
SUPPLEMENT = ROOT / "tools/desktop/notices"


def _fixture_archive(tmp_path: Path, *, missing: str | None = None) -> Path:
    archive = tmp_path / source_notices.ARCHIVE_NAME
    manifest = json.loads((SUPPLEMENT / "manifest.json").read_text())
    payloads = {
        item["path"]: (SUPPLEMENT / item["path"]).read_bytes()
        for item in manifest["files"]
    }
    payloads.update(
        {
            relative: f"upstream {relative}\n".encode()
            for relative in source_notices.SOURCE_FILES
        }
    )
    with tarfile.open(archive, "w:xz") as stream:
        for relative, payload in payloads.items():
            if relative == missing:
                continue
            member = tarfile.TarInfo(f"pyside-setup-everywhere-src-6.11.2/{relative}")
            member.size = len(payload)
            stream.addfile(member, io.BytesIO(payload))
    return archive


def _notices(tmp_path: Path, *, version: str = "6.11.2") -> Path:
    notices = tmp_path / "notices"
    notices.mkdir()
    records = [{"name": name, "version": version} for name in source_notices.PACKAGES]
    (notices / "inventory.json").write_text(json.dumps(records))
    manifest = json.loads((SUPPLEMENT / "manifest.json").read_text())
    for package in source_notices.PACKAGES:
        for item in manifest["files"]:
            destination = notices / package / "upstream" / item["path"]
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SUPPLEMENT / item["path"], destination)
    return notices


def test_selected_archive_texts_are_copied_and_clearly_scoped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = _fixture_archive(tmp_path)
    digest = "sha256:" + hashlib.sha256(archive.read_bytes()).hexdigest()
    monkeypatch.setattr(source_notices, "ARCHIVE_SHA256", digest)
    notices = _notices(tmp_path)

    result = source_notices.collect_pyside_source_notices(archive, SUPPLEMENT, notices)

    assert result["status"] == "partial_source_notice_candidate"
    assert result["binary_source_match"] == "not_verified"
    assert isinstance(result["archive"], dict)
    assert result["archive"]["name"] == archive.name
    assert str(tmp_path) not in json.dumps(result)
    assert result["archive"]["sha256"] == digest
    assert result["archive"]["version"] == "6.11.2"
    assert isinstance(result["supplemental_members_verified"], list)
    assert isinstance(result["files"], list)
    assert len(result["supplemental_members_verified"]) == 7
    assert len(result["files"]) == len(source_notices.SOURCE_FILES)
    for record in result["files"]:
        path = notices / record["notice_path"]
        relative = Path(record["archive_member"]).relative_to(
            "pyside-setup-everywhere-src-6.11.2"
        )
        assert path.read_bytes() == f"upstream {relative.as_posix()}\n".encode()
        assert (
            "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
            == record["sha256"]
        )
    assert json.loads((notices / "pyside-source/inventory.json").read_text()) == result


@pytest.mark.parametrize(
    "failure",
    (
        "wrong_hash",
        "wrong_version",
        "missing_member",
        "changed_supplement",
        "changed_copied_supplement",
        "missing_archive",
    ),
)
def test_invalid_archive_inputs_fail_before_any_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    missing = source_notices.SOURCE_FILES[0] if failure == "missing_member" else None
    archive = _fixture_archive(tmp_path, missing=missing)
    digest = "sha256:" + hashlib.sha256(archive.read_bytes()).hexdigest()
    monkeypatch.setattr(source_notices, "ARCHIVE_SHA256", digest)
    version = "6.11.3" if failure == "wrong_version" else "6.11.2"
    notices = _notices(tmp_path, version=version)
    supplement = SUPPLEMENT
    if failure == "wrong_hash":
        monkeypatch.setattr(source_notices, "ARCHIVE_SHA256", "sha256:" + "0" * 64)
    elif failure == "changed_supplement":
        supplement = tmp_path / "supplement"
        (supplement / "LICENSES").mkdir(parents=True)
        manifest = (SUPPLEMENT / "manifest.json").read_bytes()
        (supplement / "manifest.json").write_bytes(manifest)
        (supplement / "LICENSES/LGPL-3.0-only.txt").write_bytes(b"changed\n")
    elif failure == "changed_copied_supplement":
        copied = notices / "pyside6/upstream/LICENSES/LGPL-3.0-only.txt"
        copied.write_bytes(b"changed\n")
    elif failure == "missing_archive":
        archive = tmp_path / "missing" / source_notices.ARCHIVE_NAME

    with pytest.raises((ValueError, FileNotFoundError)):
        source_notices.collect_pyside_source_notices(archive, supplement, notices)

    assert not (notices / "pyside-source").exists()


def test_build_routes_explicit_source_archive_after_package_notices(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    snapshot = tmp_path / "source"
    package = snapshot / "src/cryoopt"
    package.mkdir(parents=True)
    (snapshot / "pyproject.toml").write_text('[project]\nversion = "0.1.0a3"\n')
    (package / "version.py").write_text('__version__ = "0.1.0a3"\n')
    notice_source = snapshot / "tools/desktop/notices"
    notice_source.mkdir(parents=True)
    (notice_source / "INDEX.md").write_text("# Partial notice set\n")
    output = tmp_path / "build"
    output.mkdir()
    archive = tmp_path / source_notices.ARCHIVE_NAME
    archive.write_bytes(b"candidate archive")
    events: list[str] = []

    def dependencies(
        destination: Path, _: Path, *, cryoopt_license: Path
    ) -> tuple[str, ...]:
        assert cryoopt_license == snapshot / "LICENSE"
        destination.mkdir()
        events.append("packages")
        return ("cryoopt",)

    def runtime(destination: Path) -> dict[str, object]:
        assert events == ["packages"]
        destination.mkdir()
        events.append("runtime")
        return {}

    def collect(source: Path, supplement: Path, notices: Path) -> dict[str, object]:
        assert (notices / "INDEX.md").is_file()
        assert source == archive and supplement == notice_source
        events.append("archive")
        return {}

    monkeypatch.setattr(metadata, "version", lambda _: "0.1.0a3")
    monkeypatch.setattr(build, "dependency_notices", dependencies)
    monkeypatch.setattr(build, "collect_runtime_notices", runtime)
    monkeypatch.setattr(build, "collect_pyside_source_notices", collect)
    assert build.prepare_notices(snapshot, output, archive) == ("cryoopt",)
    assert events == ["packages", "runtime", "archive"]


def test_bundled_copy_must_match_every_selected_source_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = _fixture_archive(tmp_path)
    monkeypatch.setattr(
        source_notices,
        "ARCHIVE_SHA256",
        "sha256:" + hashlib.sha256(archive.read_bytes()).hexdigest(),
    )
    notices = _notices(tmp_path)
    source_notices.collect_pyside_source_notices(archive, SUPPLEMENT, notices)
    bundle = tmp_path / "CryoOpt.app"
    packaged = bundle / "Contents/Resources/cryoopt-notices/pyside-source"
    shutil.copytree(notices / "pyside-source", packaged)

    source_notices.verify_bundled_pyside_notices(bundle, notices)
    target = packaged / "source/LICENSES/Apache-2.0.txt"
    target.write_bytes(b"changed after packaging\n")
    with pytest.raises(ValueError, match="Bundled PySide source notice differs"):
        source_notices.verify_bundled_pyside_notices(bundle, notices)


def test_bundled_copy_rejects_extra_files_and_links(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = _fixture_archive(tmp_path)
    monkeypatch.setattr(
        source_notices,
        "ARCHIVE_SHA256",
        "sha256:" + hashlib.sha256(archive.read_bytes()).hexdigest(),
    )
    notices = _notices(tmp_path)
    source_notices.collect_pyside_source_notices(archive, SUPPLEMENT, notices)
    bundle = tmp_path / "CryoOpt"
    packaged = bundle / "_internal/cryoopt-notices/pyside-source"
    shutil.copytree(notices / "pyside-source", packaged)
    extra = packaged / "source/extra.txt"
    extra.write_bytes(b"extra")
    with pytest.raises(ValueError, match="file set differs"):
        source_notices.verify_bundled_pyside_notices(bundle, notices)
    extra.unlink()
    extra.symlink_to("LICENSES/Apache-2.0.txt")
    with pytest.raises(ValueError, match="link is not allowed"):
        source_notices.verify_bundled_pyside_notices(bundle, notices)
