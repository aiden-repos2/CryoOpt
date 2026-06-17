"""Exact dpkg ownership and local copyright/common-license collection."""

import hashlib
import subprocess
from pathlib import Path
from typing import cast

import pytest
from tools.desktop import debian_notices as notices
from tools.desktop.debian_notices import DebianPackage


@pytest.fixture
def roots(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    docs, common = tmp_path / "doc", tmp_path / "common"
    (docs / "libdemo").mkdir(parents=True)
    common.mkdir()
    monkeypatch.setattr(notices, "DOC_ROOT", docs)
    monkeypatch.setattr(notices, "COMMON_ROOT", common)
    return docs, common


def _query_mock(
    monkeypatch: pytest.MonkeyPatch, results: list[tuple[int, str]]
) -> list[list[str]]:
    calls: list[list[str]] = []

    def run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        status, stdout = results.pop(0)
        return subprocess.CompletedProcess(command, status, stdout, "")

    monkeypatch.setattr(subprocess, "run", run)
    return calls


def test_exact_source_lookup_and_package_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "libdemo.so"
    source.write_bytes(b"library")
    calls = _query_mock(
        monkeypatch,
        [(0, f"libdemo:arm64: {source}\n"), (0, "libdemo:arm64\t1.2-3\tarm64\n")],
    )
    result = notices.package_owner(source)
    assert result.status == "matched"
    assert result.package == DebianPackage("libdemo:arm64", "1.2-3", "arm64")
    assert calls[0] == ["dpkg-query", "--search", str(source)]
    assert calls[1][-1] == "libdemo:arm64"


def test_resolved_usrmerge_path_can_supply_owner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "usr/libdemo.so.1"
    target.parent.mkdir()
    target.write_bytes(b"library")
    source = tmp_path / "libdemo.so"
    source.symlink_to(target)
    calls = _query_mock(
        monkeypatch,
        [
            (1, ""),
            (0, f"libdemo:arm64: {target}\n"),
            (0, "libdemo:arm64\t1.2\tarm64\n"),
        ],
    )
    assert notices.package_owner(source).status == "matched"
    assert calls[1] == ["dpkg-query", "--search", str(target)]


def test_ambiguous_owner_is_not_selected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "lib.so"
    _query_mock(monkeypatch, [(0, f"liba:arm64, libb:arm64: {source}\n")])
    result = notices.package_owner(source)
    assert result.status == "ambiguous"
    assert result.package is None
    assert result.candidates == ("liba:arm64", "libb:arm64")


def test_same_basename_at_another_path_does_not_match(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _query_mock(monkeypatch, [(0, "libdemo:arm64: /different/libdemo.so\n")])
    assert notices.package_owner(tmp_path / "libdemo.so").status == "unmatched"


def test_package_architecture_mismatch_is_explicit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "libdemo.so"
    _query_mock(
        monkeypatch,
        [
            (0, f"libdemo:arm64: {source}\n"),
            (0, "libdemo:amd64\t1.2\tamd64\n"),
        ],
    )
    result = notices.package_owner(source)
    assert result.status == "lookup_failed"
    assert result.package is None


@pytest.mark.parametrize("source", ("relative.so", "/usr/lib/lib*.so"))
def test_nonexact_query_is_rejected(source: str) -> None:
    with pytest.raises(ValueError, match="exact absolute"):
        notices.package_owner(Path(source))


def test_missing_dpkg_and_permission_denial_are_distinct(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError("dpkg-query")

    monkeypatch.setattr(subprocess, "run", missing)
    assert notices.package_owner(tmp_path / "lib.so").status == "lookup_unavailable"

    def denied(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise PermissionError("denied")

    monkeypatch.setattr(subprocess, "run", denied)
    with pytest.raises(PermissionError):
        notices.package_owner(tmp_path / "lib.so")


def test_copyright_and_referenced_common_text_are_exact(
    roots: tuple[Path, Path], tmp_path: Path
) -> None:
    docs, common = roots
    data = b"Copyright text\nSee /usr/share/common-licenses/LGPL-2.1.\n"
    (docs / "libdemo/copyright").write_bytes(data)
    license_data = b"Exact license text\r\n"
    (common / "LGPL-2.1").write_bytes(license_data)
    output = tmp_path / "collected"
    record = notices.copy_package_notices(
        DebianPackage("libdemo:arm64", "1.2", "arm64"), output
    )
    assert record["status"] == "collected"
    assert (output / "copyright").read_bytes() == data
    assert (output / "common-licenses/LGPL-2.1").read_bytes() == license_data
    files = cast(dict[str, dict[str, str]], record["files"])
    assert files["copyright"]["sha256"] == "sha256:" + hashlib.sha256(data).hexdigest()
    assert (
        files["common-licenses/LGPL-2.1"]["sha256"]
        == "sha256:" + hashlib.sha256(license_data).hexdigest()
    )


def test_missing_copyright_is_explicit(
    roots: tuple[Path, Path], tmp_path: Path
) -> None:
    record = notices.copy_package_notices(
        DebianPackage("libdemo", "1", "arm64"), tmp_path / "out"
    )
    assert record["status"] == "copyright_missing"
    assert record["files"] == {}
    assert record["missing"] == [str(roots[0] / "libdemo/copyright")]


def test_missing_common_text_preserves_available_copyright(
    roots: tuple[Path, Path], tmp_path: Path
) -> None:
    (roots[0] / "libdemo/copyright").write_text("See /usr/share/common-licenses/Absent")
    output = tmp_path / "out"
    record = notices.copy_package_notices(
        DebianPackage("libdemo", "1", "arm64"), output
    )
    assert record["status"] == "partial"
    assert record["missing"] == [str(roots[1] / "Absent")]
    assert (output / "copyright").is_file()


@pytest.mark.parametrize("kind", ("copyright", "common"))
def test_notice_symlink_escape_is_rejected(
    roots: tuple[Path, Path], tmp_path: Path, kind: str
) -> None:
    docs, common = roots
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"not a permitted notice source")
    if kind == "copyright":
        (docs / "libdemo/copyright").symlink_to(outside)
    else:
        (docs / "libdemo/copyright").write_text("/usr/share/common-licenses/Demo")
        (common / "Demo").symlink_to(outside)
    output = tmp_path / "out"
    with pytest.raises(ValueError, match="escapes"):
        notices.copy_package_notices(DebianPackage("libdemo", "1", "arm64"), output)
    assert not output.exists()


def test_unsafe_common_reference_is_rejected(
    roots: tuple[Path, Path], tmp_path: Path
) -> None:
    (roots[0] / "libdemo/copyright").write_text("/usr/share/common-licenses/../outside")
    with pytest.raises(ValueError, match="Unsafe common"):
        notices.copy_package_notices(
            DebianPackage("libdemo", "1", "arm64"), tmp_path / "out"
        )
