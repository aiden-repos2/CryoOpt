from importlib import metadata
from pathlib import Path

import pytest
from tools.desktop import build


def test_build_passes_optional_webengine_inputs_to_the_collector(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    snapshot, output = tmp_path / "source", tmp_path / "output"
    index = snapshot / "tools/desktop/notices/INDEX.md"
    index.parent.mkdir(parents=True)
    index.write_text("Internal source-notice candidate; coverage remains partial.")
    archive, credits = tmp_path / "source.tar.xz", tmp_path / "credits"
    calls: list[tuple[Path, Path, Path | None]] = []

    def dependencies(destination: Path, *_: object, **__: object) -> tuple[str, ...]:
        destination.mkdir(parents=True)
        return ("cryoopt",)

    def collect(
        source: Path, notices: Path, *, source_credits: Path | None
    ) -> dict[str, object]:
        assert (notices / "INDEX.md").read_text() == index.read_text()
        calls.append((source, notices, source_credits))
        return {"status": "partial_source_notice_candidate"}

    monkeypatch.setattr(build, "source_bundle_versions", lambda _: ("0.1.0a4", "1"))
    monkeypatch.setattr(metadata, "version", lambda _: "0.1.0a4")
    monkeypatch.setattr(build, "dependency_notices", dependencies)
    monkeypatch.setattr(build, "collect_runtime_notices", lambda _: {})
    monkeypatch.setattr(build, "collect_webengine_source_notices", collect)
    assert build.prepare_notices(snapshot, output, None, archive, credits) == (
        "cryoopt",
    )
    assert calls == [(archive, output / "notices", credits)]


def test_unbound_credits_stop_before_creating_notices(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="require the pinned source archive"):
        build.prepare_notices(
            tmp_path / "source", tmp_path, webengine_source_credits=tmp_path / "credits"
        )
    assert not (tmp_path / "notices").exists()
