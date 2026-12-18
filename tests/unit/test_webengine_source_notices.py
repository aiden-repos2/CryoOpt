import hashlib
import io
import json
import shutil
import sys
import tarfile
from pathlib import Path

import pytest
from tools.desktop import webengine_source_credits as credits
from tools.desktop import webengine_source_notices as notices
from tools.desktop.build_inventory import file_hash
from tools.desktop.pyside_source_notices import PACKAGES


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _archive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    missing: str | None = None,
    duplicate: bool = False,
    link: bool = False,
    version: str = "6.11.2",
    optional: bool = True,
    extra: dict[str, bytes] | None = None,
) -> Path:
    source = notices.SOURCE_FILES + (notices.OPTIONAL_SOURCE_FILES if optional else ())
    payloads = {relative: f"upstream {relative}\n".encode() for relative in source}
    payloads[".cmake.conf"] = f'set(QT_REPO_MODULE_VERSION "{version}")\n'.encode()
    payloads.update(extra or {})
    archive = tmp_path / notices.ARCHIVE_NAME
    with tarfile.open(archive, "w:xz") as stream:
        for relative, payload in payloads.items():
            if relative == missing:
                continue
            member = tarfile.TarInfo(f"{notices.ROOT}/{relative}")
            member.size = len(payload)
            if link and relative == notices.SOURCE_FILES[1]:
                member.type = tarfile.SYMTYPE
                member.linkname = "elsewhere"
                member.size = 0
            stream.addfile(member, io.BytesIO(payload))
            if duplicate and relative == notices.SOURCE_FILES[1]:
                stream.addfile(member, io.BytesIO(payload))
    monkeypatch.setattr(
        notices, "ARCHIVE_SHA256", "sha256:" + _sha(archive.read_bytes())
    )
    return archive


def _destination(tmp_path: Path, version: str = "6.11.2") -> Path:
    target = tmp_path / "notices"
    target.mkdir()
    (target / "inventory.json").write_text(
        json.dumps([{"name": name, "version": version} for name in PACKAGES])
    )
    return target


def _source_credits(
    tmp_path: Path, archive: Path, *, target: str | None = None
) -> tuple[Path, dict[str, bytes]]:
    source = tmp_path / "source-credits"
    source.mkdir()
    members = {
        "src/3rdparty/chromium/tools/licenses/licenses.py": b"generator source\n",
        **{
            "src/3rdparty/chromium/components/webui/about/resources/"
            + name: b"template\n"
            for name in (
                "about_credits.tmpl",
                "about_credits_entry.tmpl",
                "about_credits_reciprocal.tmpl",
            )
        },
    }
    inputs = {
        relative: {"sha256": _sha(payload), "bytes": len(payload)}
        for relative, payload in members.items()
    }
    (source / "generator-input-inventory.json").write_text(json.dumps(inputs))
    html = b"<!doctype html><title>Conservative source credits</title>\n"
    (source / "credits.html").write_bytes(html)
    original = {
        "archive_sha256": _sha(archive.read_bytes()),
        "generator_and_template_hashes": {
            relative: _sha(payload) for relative, payload in members.items()
        },
    }
    generated = {
        "command": [
            "python",
            "tools/licenses/licenses.py",
            "--target-os",
            target or credits.target_os(),
            "--enable-warnings",
            "--depfile",
            "credits.d",
            "credits",
            "credits.html",
        ],
        "returncode": 0,
        "html": {"path": "credits.html", "bytes": len(html), "sha256": _sha(html)},
        "input_inventory_sha256": _sha(
            (source / "generator-input-inventory.json").read_bytes()
        ),
        "preserved_input_file_count": len(inputs),
        "scope": "Conservative source-tree set, not exact vendor graph",
    }
    (source / "credits-generation.json").write_text(json.dumps(original))
    (source / "credits-corrected-generation.json").write_text(json.dumps(generated))
    return source, members


def _update_record(path: Path, key: str, value: object) -> None:
    record = json.loads(path.read_bytes())
    record[key] = value
    path.write_text(json.dumps(record))


@pytest.mark.parametrize("platform", ("win32", "darwin"))
def test_windows_short_notice_path_preserves_archive_member(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, platform: str
) -> None:
    monkeypatch.setattr(sys, "platform", platform)
    member = (
        "src/3rdparty/chromium/third_party/devtools-frontend/src/front_end/"
        "third_party/vscode.web-custom-data/package/LICENSE.md"
    )
    expected = "vscode.web-custom-data/LICENSE.md" if platform == "win32" else member
    archive = _archive(tmp_path, monkeypatch)
    target = _destination(tmp_path)
    result = notices.collect_webengine_source_notices(archive, target)
    assert isinstance(result["files"], list)
    entry = next(
        item
        for item in result["files"]
        if item["archive_member"] == f"{notices.ROOT}/{member}"
    )
    assert entry["notice_path"] == "webengine-source/source/" + expected
    assert entry["sha256"] == file_hash(target / entry["notice_path"])


def test_selected_notices_are_unmodified_and_explicitly_partial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = _archive(tmp_path, monkeypatch)
    target = _destination(tmp_path)
    result = notices.collect_webengine_source_notices(archive, target)
    assert result["status"] == "partial_source_notice_candidate"
    assert result["binary_source_match"] == "not_verified"
    assert isinstance(result["source_credits"], dict)
    assert result["source_credits"]["status"] == "pending"
    assert not result["optional_members_absent"]
    for source in (
        "base/third_party/icu/LICENSE",
        "third_party/devtools-frontend/src/front_end/third_party/"
        "vscode.web-custom-data/package/LICENSE.md",
        "v8/third_party/inspector_protocol/LICENSE",
    ):
        relative = "src/3rdparty/chromium/" + source
        copied = target / "webengine-source" / credits.notice_path(relative)
        assert copied.read_bytes() == f"upstream {relative}\n".encode()
    assert isinstance(result["files"], list)
    for item in result["files"]:
        copied = target / item["notice_path"]
        assert item["sha256"] == "sha256:" + _sha(copied.read_bytes())
        assert item["bytes"] == copied.stat().st_size
    assert (
        json.loads((target / "webengine-source/inventory.json").read_bytes()) == result
    )


@pytest.mark.parametrize(
    "failure",
    (
        "hash",
        "wheel_version",
        "module_version",
        "missing",
        "duplicate",
        "link",
        "archive_limit",
        "member_limit",
        "file_limit",
        "expanded_limit",
        "payload_limit",
        "changed_archive",
        "archive_link",
        "destination_exists",
    ),
)
def test_bad_source_inputs_are_rejected_before_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    archive = _archive(
        tmp_path,
        monkeypatch,
        missing=notices.SOURCE_FILES[1] if failure == "missing" else None,
        duplicate=failure == "duplicate",
        link=failure == "link",
        version="6.11.3" if failure == "module_version" else "6.11.2",
    )
    target = _destination(
        tmp_path, "6.11.3" if failure == "wheel_version" else "6.11.2"
    )
    if failure == "hash":
        monkeypatch.setattr(notices, "ARCHIVE_SHA256", "sha256:" + "0" * 64)
    elif failure.endswith("_limit"):
        monkeypatch.setattr(notices, "_" + failure.upper(), 1)
    elif failure == "changed_archive":
        original_hash = file_hash
        calls = 0

        def changed(path: Path) -> str:
            nonlocal calls
            if path == archive:
                calls += 1
                if calls == 2:
                    return "sha256:" + "0" * 64
            return original_hash(path)

        monkeypatch.setattr(notices, "file_hash", changed)
    elif failure == "archive_link":
        original = tmp_path / "original.tar.xz"
        archive.rename(original)
        archive.symlink_to(original)
    elif failure == "destination_exists":
        (target / "webengine-source").mkdir()
    with pytest.raises((ValueError, FileExistsError)):
        notices.collect_webengine_source_notices(archive, target)
    assert not (target / "webengine-source/inventory.json").exists()


def test_absent_optional_members_are_recorded_without_claiming_coverage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = _archive(tmp_path, monkeypatch, optional=False)
    result = notices.collect_webengine_source_notices(archive, _destination(tmp_path))
    assert result["optional_members_absent"] == sorted(notices.OPTIONAL_SOURCE_FILES)


def test_copied_notice_hash_is_verified(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = _archive(tmp_path, monkeypatch)
    target = _destination(tmp_path)
    original_hash = file_hash
    monkeypatch.setattr(
        notices,
        "file_hash",
        lambda path: (
            "sha256:" + "0" * 64
            if "webengine-source" in path.parts
            else original_hash(path)
        ),
    )
    with pytest.raises(ValueError, match="Copied WebEngine"):
        notices.collect_webengine_source_notices(archive, target)
    assert not (target / "webengine-source/inventory.json").exists()


@pytest.mark.parametrize(
    ("platform", "target_os"), (("win32", "mac"), ("darwin", "win"))
)
def test_wrong_platform_credits_are_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, platform: str, target_os: str
) -> None:
    archive = _archive(tmp_path, monkeypatch)
    source, _ = _source_credits(tmp_path, archive, target=target_os)
    monkeypatch.setattr(sys, "platform", platform)
    with pytest.raises(ValueError, match="generation binding"):
        credits.credits_inputs(source, notices.ARCHIVE_SHA256)


@pytest.mark.parametrize(
    ("platform", "target_os"), (("darwin", "mac"), ("win32", "win"), ("linux", "linux"))
)
def test_retained_credits_bind_html_and_all_source_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, platform: str, target_os: str
) -> None:
    monkeypatch.setattr(sys, "platform", platform)
    archive = _archive(tmp_path, monkeypatch)
    source, extra = _source_credits(tmp_path, archive, target=target_os)
    archive = _archive(tmp_path, monkeypatch, extra=extra)
    _update_record(
        source / "credits-generation.json", "archive_sha256", _sha(archive.read_bytes())
    )
    _update_record(source / "credits-generation.json", "cwd", str(tmp_path))
    _update_record(source / "credits-corrected-generation.json", "log", str(tmp_path))
    digest_for_original = credits.digest(
        (source / "credits-generation.json").read_bytes()
    )
    target = _destination(tmp_path)
    result = notices.collect_webengine_source_notices(
        archive, target, source_credits=source
    )
    assert str(tmp_path) not in json.dumps(result)
    public = target / "webengine-source/credits"
    assert {file.name for file in public.iterdir()} == {
        "chromium-credits.html",
        "verified-inputs.json",
    }
    evidence = json.loads((public / "verified-inputs.json").read_bytes())
    assert str(tmp_path) not in json.dumps(evidence)
    assert evidence["target_os"] == target_os
    assert set(evidence["inputs"]) == set(extra)
    assert evidence["records"]["credits-generation.json"] == digest_for_original
    assert result["source_credits"] == {
        "status": "collected_partial",
        "scope": "conservative_source_tree_not_exact_binary",
        "source_inputs_verified": len(extra),
    }
    assert (target / "webengine-source/credits/chromium-credits.html").read_bytes() == (
        source / "credits.html"
    ).read_bytes()


@pytest.mark.parametrize(
    "failure",
    (
        "html",
        "archive",
        "input_hash",
        "input_path",
        "input_size",
        "inventory_hash",
        "failed_generation",
        "target_command",
        "generator_hash",
        "changed_credits",
        "record_limit",
        "html_limit",
        "input_limit",
    ),
)
def test_invalid_or_changed_credits_fail_before_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    archive = _archive(tmp_path, monkeypatch)
    source, extra = _source_credits(tmp_path, archive)
    archive = _archive(tmp_path, monkeypatch, extra=extra)
    original = source / "credits-generation.json"
    generated = source / "credits-corrected-generation.json"
    inventory = source / "generator-input-inventory.json"
    _update_record(original, "archive_sha256", _sha(archive.read_bytes()))
    if failure == "html":
        (source / "credits.html").write_bytes(b"changed\n")
    elif failure == "archive":
        _update_record(original, "archive_sha256", "0" * 64)
    elif failure in ("input_hash", "input_path", "input_size"):
        inputs = json.loads(inventory.read_bytes())
        relative = next(iter(inputs))
        if failure == "input_path":
            inputs["../escape"] = inputs.pop(relative)
        elif failure == "input_hash":
            inputs[relative]["sha256"] = "0" * 64
        else:
            inputs[relative]["bytes"] = -1
        inventory.write_text(json.dumps(inputs))
        _update_record(
            generated, "input_inventory_sha256", _sha(inventory.read_bytes())
        )
    elif failure == "inventory_hash":
        _update_record(generated, "input_inventory_sha256", "0" * 64)
    elif failure == "failed_generation":
        _update_record(generated, "returncode", 1)
    elif failure == "target_command":
        _update_record(
            generated,
            "command",
            ["python", "tools/licenses/licenses.py", "--target", "vendor"],
        )
    elif failure == "generator_hash":
        identities = json.loads(original.read_bytes())["generator_and_template_hashes"]
        identities[next(iter(identities))] = "0" * 64
        _update_record(original, "generator_and_template_hashes", identities)
    elif failure == "changed_credits":
        read = notices._archive_texts

        def changed(
            path: Path, inputs: dict[str, tuple[str, int | None]]
        ) -> dict[str, bytes]:
            payloads = read(path, inputs)
            (source / "credits.html").write_bytes(b"changed during collection\n")
            return payloads

        monkeypatch.setattr(notices, "_archive_texts", changed)
    elif failure.endswith("_limit"):
        monkeypatch.setattr(credits, "_" + failure.upper(), 1)
    target = _destination(tmp_path)
    with pytest.raises(ValueError):
        notices.collect_webengine_source_notices(archive, target, source_credits=source)
    assert not (target / "webengine-source").exists()


@pytest.mark.parametrize(
    "failure",
    (
        None,
        "copy",
        "extra",
        "link",
        "inventory_path",
        "inventory_version",
        "member_identity",
    ),
)
@pytest.mark.parametrize("app", (True, False))
def test_bundled_notice_set_must_match_exactly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str | None, app: bool
) -> None:
    archive = _archive(tmp_path, monkeypatch)
    target = _destination(tmp_path)
    notices.collect_webengine_source_notices(archive, target)
    bundle = tmp_path / ("CryoOpt.app" if app else "CryoOpt")
    packaged = bundle / (
        "Contents/Resources/cryoopt-notices/webengine-source"
        if app
        else "_internal/cryoopt-notices/webengine-source"
    )
    shutil.copytree(target / "webengine-source", packaged)
    if failure == "copy":
        (packaged / "source/.cmake.conf").write_bytes(b"changed after packaging\n")
    elif failure in ("extra", "link"):
        extra = packaged / "extra.txt"
        extra.write_bytes(b"unexpected\n") if failure == "extra" else extra.symlink_to(
            "source/.cmake.conf"
        )
    elif failure in ("inventory_path", "inventory_version", "member_identity"):
        record = target / "webengine-source/inventory.json"
        payload = json.loads(record.read_bytes())
        if failure == "inventory_path":
            payload["files"][0]["notice_path"] = "../escape"
        elif failure == "inventory_version":
            payload["archive"]["version"] = "6.11.3"
        else:
            payload["files"][0]["archive_member"] = "unassociated/member"
        record.write_text(json.dumps(payload))
    if failure is None:
        notices.verify_bundled_webengine_notices(bundle, target)
    else:
        with pytest.raises(ValueError):
            notices.verify_bundled_webengine_notices(bundle, target)
