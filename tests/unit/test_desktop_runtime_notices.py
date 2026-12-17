"""Runtime provider notices come only from the active, exact installed sources."""

import hashlib
import importlib.metadata as metadata
import json
import platform
import sys
import sysconfig
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest
from tools.desktop import runtime_notices as notices


def _hash(payload: bytes) -> str:
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def _providers(inventory: dict[str, object]) -> dict[str, dict[str, object]]:
    return cast(dict[str, dict[str, object]], inventory["providers"])


@pytest.fixture
def sources(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    prefix = tmp_path / "python"
    stdlib = prefix / "lib/python3.12"
    stdlib.mkdir(parents=True)
    (stdlib / "LICENSE.txt").write_bytes(b"Python 3.12 provider notice\r\n")
    info = tmp_path / "site-packages/pyinstaller-6.22.2.dist-info"
    (info / "licenses").mkdir(parents=True)
    (info / "METADATA").write_text(
        "Name: pyinstaller\nVersion: 6.22.2\nLicense-File: COPYING.txt\n"
    )
    (info / "licenses/COPYING.txt").write_bytes(b"Exact bootloader exception\r\n")
    (info / "RECORD").write_text(
        f"{info.name}/METADATA,,\n{info.name}/licenses/COPYING.txt,,\n"
    )
    monkeypatch.setattr(sys, "base_prefix", str(prefix))
    monkeypatch.setattr(sysconfig, "get_path", lambda name: str(stdlib))
    monkeypatch.setattr(platform, "python_version", lambda: "3.12.12")
    distribution = metadata.PathDistribution(info)
    monkeypatch.setattr(metadata, "distributions", lambda **kwargs: (distribution,))
    return stdlib, info


def test_exact_provider_bytes_versions_paths_and_inventory(
    sources: tuple[Path, Path], tmp_path: Path
) -> None:
    stdlib, info = sources
    output = tmp_path / "runtime"
    inventory = notices.collect_runtime_notices(output)
    providers = _providers(inventory)
    assert inventory["status"] == "partial"
    assert providers["cpython"]["version"] == "3.12.12"
    assert providers["cpython"]["version_detail"] == sys.version
    assert providers["cpython"]["source_root"] == str(stdlib.parents[1])
    assert providers["cpython"]["stdlib_path"] == str(stdlib)
    assert providers["pyinstaller"]["version"] == "6.22.2"
    assert providers["pyinstaller"]["source_root"] == str(info)
    assert providers["pyinstaller"]["declared_license_files"] == ["COPYING.txt"]
    for provider, source, relative in (
        ("cpython", stdlib / "LICENSE.txt", "cpython/LICENSE.txt"),
        ("pyinstaller", info / "licenses/COPYING.txt", "pyinstaller/COPYING.txt"),
    ):
        payload = source.read_bytes()
        assert providers[provider]["status"] == "collected"
        files = cast(dict[str, dict[str, object]], providers[provider]["files"])
        assert files[relative] == {
            "source_path": str(source),
            "resolved_source_path": str(source),
            "sha256": _hash(payload),
            "bytes": len(payload),
        }
        assert (output / relative).read_bytes() == payload
    public_text = (output / "inventory.json").read_text()
    assert str(tmp_path) not in public_text
    public = json.loads(public_text)
    assert public["limitations"] == inventory["limitations"]
    for name, provider_record in providers.items():
        shipped = public["providers"][name]
        assert shipped["version"] == provider_record["version"]
        assert shipped["status"] == "collected"
        assert "source_root" not in shipped
        for path, record in shipped["files"].items():
            data = (output / path).read_bytes()
            assert record == {"sha256": _hash(data), "bytes": len(data)}


def test_python_313_uses_its_own_text_not_the_312_neighbor(
    sources: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stdlib = sources[0].with_name("python3.13")
    stdlib.mkdir()
    (stdlib / "LICENSE.txt").write_bytes(b"Distinct Python 3.13.15 notice")
    monkeypatch.setattr(sysconfig, "get_path", lambda name: str(stdlib))
    monkeypatch.setattr(platform, "python_version", lambda: "3.13.15")
    output = tmp_path / "runtime"
    inventory = notices.collect_runtime_notices(output)
    assert _providers(inventory)["cpython"]["version"] == "3.13.15"
    assert (
        output / "cpython/LICENSE.txt"
    ).read_bytes() == b"Distinct Python 3.13.15 notice"


def test_windows_python_root_license_is_collected_when_absent_from_stdlib(
    sources: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stdlib, _ = sources
    (stdlib / "LICENSE.txt").unlink()
    source = Path(sys.base_prefix) / "LICENSE.txt"
    source.write_bytes(b"Exact Windows interpreter-root notice\r\n")
    monkeypatch.setattr(sys, "platform", "win32")

    output = tmp_path / "runtime"
    record = _providers(notices.collect_runtime_notices(output))["cpython"]

    assert record["status"] == "collected"
    assert record["source_path"] == str(source)
    assert (output / "cpython/LICENSE.txt").read_bytes() == source.read_bytes()


@pytest.mark.parametrize("platform", ("darwin", "linux", "win32"))
def test_existing_stdlib_notice_is_preferred_over_interpreter_root(
    sources: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    platform: str,
) -> None:
    (Path(sys.base_prefix) / "LICENSE.txt").write_bytes(b"Different root notice")
    monkeypatch.setattr(sys, "platform", platform)
    inventory = notices.collect_runtime_notices(tmp_path / "runtime")
    record = _providers(inventory)["cpython"]
    assert record["source_path"] == str(sources[0] / "LICENSE.txt")


def test_windows_does_not_replace_empty_stdlib_notice_with_root_notice(
    sources: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (sources[0] / "LICENSE.txt").write_bytes(b"")
    (Path(sys.base_prefix) / "LICENSE.txt").write_bytes(b"Root notice")
    monkeypatch.setattr(sys, "platform", "win32")
    inventory = notices.collect_runtime_notices(tmp_path / "runtime")
    record = _providers(inventory)["cpython"]
    assert record["status"] == "notice_empty"
    assert record["files"] == {}


@pytest.mark.parametrize("provider", ("cpython", "pyinstaller"))
def test_missing_notice_is_explicit_without_substitution(
    sources: tuple[Path, Path], tmp_path: Path, provider: str
) -> None:
    source = (
        sources[0] / "LICENSE.txt"
        if provider == "cpython"
        else sources[1] / "licenses/COPYING.txt"
    )
    source.unlink()
    record = _providers(notices.collect_runtime_notices(tmp_path / "runtime"))[provider]
    assert record["status"] == "notice_missing"
    assert record["files"] == {}


@pytest.mark.parametrize("count", (0, 2))
def test_missing_and_ambiguous_installed_distribution(
    sources: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    count: int,
) -> None:
    distribution = metadata.PathDistribution(sources[1])
    monkeypatch.setattr(
        metadata, "distributions", lambda **kwargs: [distribution] * count
    )
    record = _providers(notices.collect_runtime_notices(tmp_path / "runtime"))[
        "pyinstaller"
    ]
    assert record["status"] == (
        "metadata_missing" if count == 0 else "metadata_ambiguous"
    )
    assert record["files"] == {}


@pytest.mark.parametrize(
    ("headers", "status"),
    (
        ("", "metadata_missing"),
        ("License-File: LICENSE\n", "metadata_missing"),
        (
            "License-File: COPYING.txt\nLicense-File: COPYING.txt\n",
            "metadata_ambiguous",
        ),
    ),
)
def test_missing_or_ambiguous_declared_copying_metadata(
    sources: tuple[Path, Path], tmp_path: Path, headers: str, status: str
) -> None:
    (sources[1] / "METADATA").write_text(
        "Name: pyinstaller\nVersion: 6.22.2\n" + headers
    )
    record = _providers(notices.collect_runtime_notices(tmp_path / "runtime"))[
        "pyinstaller"
    ]
    assert record["status"] == status and record["files"] == {}


@pytest.mark.parametrize(
    "kind", ("record_missing", "file_unlisted", "multiple_files", "multiple_metadata")
)
def test_missing_and_ambiguous_record_entries(
    sources: tuple[Path, Path], tmp_path: Path, kind: str
) -> None:
    info = sources[1]
    record = info / "RECORD"
    if kind == "record_missing":
        record.unlink()
    elif kind == "file_unlisted":
        record.write_text(f"{info.name}/METADATA,,\n")
    else:
        extra = (
            info / "COPYING.txt"
            if kind == "multiple_files"
            else info.parent / "another.dist-info/METADATA"
        )
        extra.parent.mkdir(exist_ok=True)
        extra.write_bytes(b"Another indexed provider file")
        addition = (
            f"{info.name}/COPYING.txt,,\n"
            if kind == "multiple_files"
            else "another.dist-info/METADATA,,\n"
        )
        record.write_text(record.read_text() + addition)
    result = _providers(notices.collect_runtime_notices(tmp_path / "runtime"))[
        "pyinstaller"
    ]
    expected = {
        "record_missing": "metadata_missing",
        "file_unlisted": "notice_missing",
        "multiple_files": "notice_ambiguous",
        "multiple_metadata": "metadata_ambiguous",
    }
    assert result["status"] == expected[kind] and result["files"] == {}


@pytest.mark.parametrize(
    "value", ("../COPYING.txt", "/COPYING.txt", "a\\COPYING.txt", "a//COPYING.txt")
)
def test_unsafe_declared_paths_fail_before_publication(
    sources: tuple[Path, Path], tmp_path: Path, value: str
) -> None:
    (sources[1] / "METADATA").write_text(
        f"Name: pyinstaller\nVersion: 6.22.2\nLicense-File: {value}\n"
    )
    output = tmp_path / "runtime"
    with pytest.raises(ValueError, match="remain relative"):
        notices.collect_runtime_notices(output)
    assert not output.exists()


@pytest.mark.parametrize("provider", ("cpython", "pyinstaller"))
def test_notice_symlink_cannot_escape_provider_root(
    sources: tuple[Path, Path], tmp_path: Path, provider: str
) -> None:
    outside = tmp_path / "outside"
    outside.write_bytes(b"Unrelated notice")
    source = (
        sources[0] / "LICENSE.txt"
        if provider == "cpython"
        else sources[1] / "licenses/COPYING.txt"
    )
    source.unlink()
    source.symlink_to(outside)
    output = tmp_path / "runtime"
    with pytest.raises(ValueError, match="escapes"):
        notices.collect_runtime_notices(output)
    assert not output.exists()


def test_unsafe_record_path_is_not_used(
    sources: tuple[Path, Path], tmp_path: Path
) -> None:
    info = sources[1]
    (info.parent.parent / "COPYING.txt").write_bytes(b"Outside provider")
    (info / "RECORD").write_text(f"{info.name}/METADATA,,\n../COPYING.txt,,\n")
    with pytest.raises(ValueError, match="remain relative"):
        notices.collect_runtime_notices(tmp_path / "runtime")
    assert not (tmp_path / "runtime").exists()


def test_existing_output_is_preserved(
    sources: tuple[Path, Path], tmp_path: Path
) -> None:
    output = tmp_path / "runtime"
    output.mkdir()
    (output / "sentinel").write_bytes(b"Retain")
    with pytest.raises(FileExistsError):
        notices.collect_runtime_notices(output)
    assert list(output.iterdir()) == [output / "sentinel"]
    assert (output / "sentinel").read_bytes() == b"Retain"


@pytest.mark.parametrize("operation", ("read", "mkdir"))
def test_permission_errors_propagate_without_fallback(
    sources: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
) -> None:
    output = tmp_path / "runtime"
    original = cast(
        Callable[..., object], Path.open if operation == "read" else Path.mkdir
    )
    target = sources[0] / "LICENSE.txt" if operation == "read" else output

    def denied(path: Path, *args: object, **kwargs: object) -> object:
        if path == target:
            raise PermissionError("Owner approval required")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open" if operation == "read" else "mkdir", denied)
    with pytest.raises(PermissionError, match="Owner approval"):
        notices.collect_runtime_notices(output)
    assert not output.exists()


def test_publication_uses_the_bytes_that_were_hashed(
    sources: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "runtime"
    source = sources[0] / "LICENSE.txt"
    original_bytes = source.read_bytes()
    mkdir = Path.mkdir

    def changed(
        path: Path, mode: int = 0o777, parents: bool = False, exist_ok: bool = False
    ) -> None:
        if path == output:
            source.write_bytes(b"Changed after planning")
        mkdir(path, mode, parents, exist_ok)

    monkeypatch.setattr(Path, "mkdir", changed)
    inventory = notices.collect_runtime_notices(output)
    assert (output / "cpython/LICENSE.txt").read_bytes() == original_bytes
    files = cast(
        dict[str, dict[str, object]], _providers(inventory)["cpython"]["files"]
    )
    assert files["cpython/LICENSE.txt"]["sha256"] == _hash(original_bytes)


@pytest.mark.parametrize("payload", (b"", b" \n\t"))
@pytest.mark.parametrize("provider", ("cpython", "pyinstaller"))
def test_empty_notice_remains_explicitly_uncollected(
    sources: tuple[Path, Path], tmp_path: Path, payload: bytes, provider: str
) -> None:
    source = (
        sources[0] / "LICENSE.txt"
        if provider == "cpython"
        else sources[1] / "licenses/COPYING.txt"
    )
    source.write_bytes(payload)
    output = tmp_path / "runtime"
    record = _providers(notices.collect_runtime_notices(output))[provider]
    assert record["status"] == "notice_empty" and record["files"] == {}
    assert not (output / provider).exists()


@pytest.mark.parametrize("headers", ("Name: pyinstaller\n", "Version: 6.22.2\n"))
def test_missing_distribution_identity_is_explicit(
    sources: tuple[Path, Path], tmp_path: Path, headers: str
) -> None:
    (sources[1] / "METADATA").write_text(headers + "License-File: COPYING.txt\n")
    record = _providers(notices.collect_runtime_notices(tmp_path / "runtime"))[
        "pyinstaller"
    ]
    assert record["status"] == "metadata_missing" and record["files"] == {}


@pytest.mark.parametrize("kind", ("missing", "relative", "outside"))
def test_stdlib_metadata_is_not_replaced_by_guessed_paths(
    sources: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
) -> None:
    value = {"missing": "", "relative": "lib/python3.12", "outside": str(tmp_path)}[
        kind
    ]
    monkeypatch.setattr(sysconfig, "get_path", lambda name: value)
    output = tmp_path / "runtime"
    if kind == "missing":
        record = _providers(notices.collect_runtime_notices(output))["cpython"]
        assert record["status"] == "metadata_missing" and record["files"] == {}
    else:
        with pytest.raises(ValueError, match=r"absolute|escapes"):
            notices.collect_runtime_notices(output)
        assert not output.exists()


def test_safe_provider_link_retains_original_and_resolved_source(
    sources: tuple[Path, Path], tmp_path: Path
) -> None:
    source = sources[0] / "LICENSE.txt"
    target = source.with_name("provider-license.txt")
    source.rename(target)
    source.symlink_to(target.name)
    record = _providers(notices.collect_runtime_notices(tmp_path / "runtime"))[
        "cpython"
    ]
    files = cast(dict[str, dict[str, object]], record["files"])
    assert files["cpython/LICENSE.txt"]["source_path"] == str(source)
    assert files["cpython/LICENSE.txt"]["resolved_source_path"] == str(target)


def test_oversized_notice_is_rejected_before_publication(
    sources: tuple[Path, Path], tmp_path: Path
) -> None:
    (sources[0] / "LICENSE.txt").write_bytes(b"x" * (2 * 1024 * 1024 + 1))
    with pytest.raises(ValueError, match="supported text size"):
        notices.collect_runtime_notices(tmp_path / "runtime")
    assert not (tmp_path / "runtime").exists()
