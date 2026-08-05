"""Outer signing cannot silently change already recorded runtime providers."""

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from tools.desktop import (
    frozen_runtime_inventory,
    frozen_runtime_manifest,
    matched_packaging,
)
from tools.desktop.matched_build import MatchedBuildInput

from cryoopt.gui import qt_runtime_records


@pytest.mark.parametrize(
    "fault",
    [
        None,
        "sign",
        "verify",
        "manifest",
        "inventory",
        "providers",
        "timeout-sign",
        "timeout-verify",
        "oserror-sign",
        "oserror-verify",
        "inventory-read",
        "inventory-inspect",
    ],
)
def test_signing_is_outer_only_then_verified_without_changing_runtime(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fault: str | None,
) -> None:
    bundle = tmp_path / "dist/CryoOpt.app"
    record = bundle / "Contents/Resources/qt-runtime.json"
    context = cast(
        MatchedBuildInput,
        SimpleNamespace(
            manifest=SimpleNamespace(root=tmp_path / "runtime"),
        ),
    )
    manifest = SimpleNamespace(
        inventory=SimpleNamespace(path=record.with_name("qt-runtime-files.json"))
    )
    expected = {
        "files": {"Frameworks/native": {"sha256": "before", "bytes": 6}},
        "bytes": 6,
    }
    events: list[str] = []
    commands: list[list[str]] = []
    failures: dict[str, Exception] = {
        **{
            f"timeout-{step}": subprocess.TimeoutExpired(
                "codesign", 120, output=b"partial output\xff", stderr=b"partial error"
            )
            for step in ("sign", "verify")
        },
        **{
            f"oserror-{step}": PermissionError("codesign denied")
            for step in ("sign", "verify")
        },
        "providers": qt_runtime_records.QtRuntimeError("provider hash changed"),
        "inventory-read": ValueError("invalid inventory"),
        "inventory-inspect": PermissionError("inventory denied"),
    }

    def emit(*_: Any) -> Path:
        events.append("manifest")
        return record

    def run(command: list[str], **kwargs: Any) -> Any:
        step = "verify" if "--verify" in command else "sign"
        events.append(step)
        commands.append(command)
        assert kwargs == {"capture_output": True, "text": True, "timeout": 120}
        if fault in {f"timeout-{step}", f"oserror-{step}"}:
            raise failures[fault]
        return SimpleNamespace(
            returncode=int(fault == step), stdout="", stderr="diagnostic"
        )

    def digest(_: Path) -> str:
        return "changed" if fault == "manifest" and len(commands) == 2 else "original"

    def load(_: Path) -> SimpleNamespace:
        if fault == "providers" and len(commands) == 2:
            raise failures[fault]
        return manifest

    def inventory(*_: Any) -> dict[str, object]:
        if fault == "inventory-inspect":
            raise failures[fault]
        return {} if fault == "inventory" else expected

    def read(*_: Any) -> dict[str, object]:
        if fault == "inventory-read":
            raise failures[fault]
        return expected

    monkeypatch.setattr(frozen_runtime_manifest, "emit_frozen_manifest", emit)
    monkeypatch.setattr(matched_packaging, "load_runtime_manifest", load)
    monkeypatch.setattr(matched_packaging, "file_hash", digest)
    monkeypatch.setattr("tools.desktop.matched_packaging.subprocess.run", run)
    monkeypatch.setattr(qt_runtime_records, "read_json", read)
    monkeypatch.setattr(
        frozen_runtime_inventory,
        "bundle_runtime_inventory",
        inventory,
    )
    if fault is None:
        matched_packaging.finalize_matched_bundle(bundle, context)
        result = json.loads((tmp_path / "qt-outer-signature.json").read_text())
        assert result["runtime_inventory_unchanged"] is True
        assert result["manifest_sha256"] == "original"
    else:
        failure = failures.get(fault)
        with pytest.raises(type(failure) if failure else RuntimeError) as caught:
            matched_packaging.finalize_matched_bundle(bundle, context)
        if failure is not None:
            assert caught.value is failure
        output = tmp_path / "qt-outer-signature.json"
        result = json.loads(output.read_text())
        assert set(result) == {"steps", "error"}
        assert result["error"] == {
            "type": type(caught.value).__name__,
            "message": str(caught.value),
        }
        assert [item["command"] for item in result["steps"]] == commands
        for item in result["steps"]:
            if item["returncode"] is not None:
                assert item["stderr"] == "diagnostic"
        if fault.startswith(("timeout-", "oserror-")):
            last = result["steps"][-1]
            assert last["returncode"] is None
            assert last["error"] == result["error"]
            assert last["stdout"] == (
                "partial output\ufffd" if fault.startswith("timeout-") else ""
            )
            assert last["stderr"] == (
                "partial error" if fault.startswith("timeout-") else ""
            )
    assert events[:2] == ["manifest", "sign"]
    assert commands[0] == ["/usr/bin/codesign", "--force", "--sign", "-", str(bundle)]
    if fault not in {"sign", "timeout-sign", "oserror-sign"}:
        assert events == ["manifest", "sign", "verify"]
        assert "--deep" in commands[1] and "--strict" in commands[1]


def test_emission_failure_never_attempts_signing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: Any) -> None:
        raise ValueError("unmatched collection")

    monkeypatch.setattr(frozen_runtime_manifest, "emit_frozen_manifest", fail)
    monkeypatch.setattr(
        "tools.desktop.matched_packaging.subprocess.run",
        lambda *_a, **_k: pytest.fail("must not sign"),
    )
    context = cast(
        MatchedBuildInput,
        SimpleNamespace(manifest=SimpleNamespace(root=tmp_path / "runtime")),
    )
    with pytest.raises(ValueError, match="unmatched collection"):
        matched_packaging.finalize_matched_bundle(tmp_path / "CryoOpt.app", context)


def test_diagnostic_write_failure_keeps_the_original_exception(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = PermissionError("codesign denied")

    def run(*_: Any, **__: Any) -> None:
        raise original

    def write(*_: Any) -> None:
        raise PermissionError("diagnostic record denied")

    monkeypatch.setattr(
        frozen_runtime_manifest, "emit_frozen_manifest", lambda *_: tmp_path / "record"
    )
    monkeypatch.setattr(matched_packaging, "load_runtime_manifest", lambda _: None)
    monkeypatch.setattr(matched_packaging, "file_hash", lambda _: "before")
    monkeypatch.setattr("tools.desktop.matched_packaging.subprocess.run", run)
    monkeypatch.setattr(matched_packaging, "write_json", write)
    context = cast(
        MatchedBuildInput,
        SimpleNamespace(manifest=SimpleNamespace(root=tmp_path / "runtime")),
    )
    with pytest.raises(PermissionError) as caught:
        matched_packaging.finalize_matched_bundle(tmp_path / "CryoOpt.app", context)
    assert caught.value is original
    assert any("diagnostic record denied" in note for note in original.__notes__)
