import hashlib
import io
import json
import tarfile
from pathlib import Path

import pytest
from tools.desktop import qt_module_notices as modules
from tools.desktop.pyside_source_notices import PACKAGES, VERSION


@pytest.fixture
def release(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    name = f"qtsvg-everywhere-src-{VERSION}"
    archive = tmp_path / f"{name}.tar.xz"
    with tarfile.open(archive, "w:xz") as stream:
        for path, content in (
            (".cmake.conf", f'set(QT_REPO_MODULE_VERSION "{VERSION}")'.encode()),
            ("LICENSES/test.txt", b"Source text"),
        ):
            member = tarfile.TarInfo(f"{name}/{path}")
            member.size = len(content)
            stream.addfile(member, io.BytesIO(content))
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    monkeypatch.setattr(
        modules, "ARCHIVES", {"qtsvg": (archive.stat().st_size, digest)}
    )
    (tmp_path / "inventory.json").write_text(
        json.dumps([{"name": package, "version": VERSION} for package in PACKAGES])
    )
    return archive


def test_source_subset_is_portable_and_preserves_gaps(release: Path) -> None:
    notices = release.parent
    modules.collect_qt_module_notices(notices, notices)
    target = notices / "qt-modules/qtsvg"
    assert (target / "source/LICENSES/test.txt").read_bytes() == b"Source text"
    text = (target / "inventory.json").read_text()
    assert str(notices) not in text
    assert "source_path" not in text and "source_root" not in text
    record = json.loads(text)
    assert record["module"] == "qtsvg"
    assert record["status"] == "partial"
    assert record["missing"][0]["source_relative_path"] == "qt_attribution.json"
    assert record["binary_source_match"] == "not_verified"
    assert (
        record["archive"]["sha256"]
        == "sha256:" + hashlib.sha256(release.read_bytes()).hexdigest()
    )
    with pytest.raises(FileExistsError):
        modules.collect_qt_module_notices(notices, notices)


def test_reject_unpinned_bytes_before_extraction(release: Path) -> None:
    release.write_bytes(b"x" * release.stat().st_size)
    with pytest.raises(ValueError, match="archive"):
        modules.collect_qt_module_notices(release.parent, release.parent)
    assert not (release.parent / "qt-modules/qtsvg").exists()


def test_reject_mismatched_wheels(release: Path) -> None:
    (release.parent / "inventory.json").write_text("[]")
    with pytest.raises(ValueError, match="wheels"):
        modules.collect_qt_module_notices(release.parent, release.parent)


def test_copy_exact_attribution_inputs_only(
    release: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Unrelated Qt test sources may exceed the Windows path length limit."""
    root = f"qtsvg-everywhere-src-{VERSION}"
    entry = {
        "Id": "example",
        "Name": "Example",
        "License": "MIT",
        "LicenseId": "MIT",
        "LicenseFiles": ["../../terms/one", "terms"],
        "CopyrightFile": "../owner",
    }
    originals = {
        ".cmake.conf": f'set(QT_REPO_MODULE_VERSION "{VERSION}")'.encode(),
        "LICENSES/MIT.txt": b"Root license",
        "terms/one": b"First license",
        "src/lib/qt_attribution.json": json.dumps(entry).encode(),
        "src/lib/terms": b"Second license",
        "src/owner": b"Copyright",
    }
    with tarfile.open(release, "w:xz") as stream:
        for path, content in {**originals, "tests/irrelevant.cpp": b"skip"}.items():
            member = tarfile.TarInfo(f"{root}/{path}")
            member.size = len(content)
            stream.addfile(member, io.BytesIO(content))
    digest = hashlib.sha256(release.read_bytes()).hexdigest()
    monkeypatch.setattr(
        modules, "ARCHIVES", {"qtsvg": (release.stat().st_size, digest)}
    )
    collect = modules.collect_qtbase_notices

    def check_source(source: Path, destination: Path) -> dict[str, object]:
        files = {
            f.relative_to(source).as_posix(): f.read_bytes()
            for f in source.rglob("*")
            if f.is_file()
        }
        assert files == originals
        return collect(source, destination)

    monkeypatch.setattr(modules, "collect_qtbase_notices", check_source)
    modules.collect_qt_module_notices(release.parent, release.parent)
    manifest = release.parent / "qt-modules/qtsvg/inventory.json"
    assert json.loads(manifest.read_bytes())["status"] == "collected"
