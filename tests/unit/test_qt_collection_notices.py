"""Build-owned source/license notices are not active Qt provider inputs."""

from pathlib import Path

import pytest
from tests.unit._matched_build_fixture import collection, make_context
from tools.desktop.matched_build import MatchedBuildInput
from tools.desktop.qt_collection import verify_qt_collection

from cryoopt.gui.qt_runtime_records import QtRuntimeError

NOTICE = "pyside6-addons/upstream/sources/pyside6/PySide6/licensecomment.txt"


@pytest.fixture
def notice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[MatchedBuildInput, Path]:
    monkeypatch.setattr("tools.desktop.matched_build.sys.platform", "darwin")
    monkeypatch.setattr("tools.desktop.matched_build.platform.machine", lambda: "arm64")
    context = make_context(tmp_path)
    source = context.manifest.root.parent / "notices" / NOTICE
    source.parent.mkdir(parents=True)
    source.write_text("Exact upstream license/source notice, not executable.\n")
    return context, source


def test_canonical_notice_data_is_not_a_qt_provider(
    notice: tuple[MatchedBuildInput, Path],
) -> None:
    context, source = notice
    binaries, datas, pure = collection(context)
    expected = verify_qt_collection(context, binaries, datas, pure=pure)
    entry = (f"cryoopt-notices/{NOTICE}", str(source), "DATA")
    actual = verify_qt_collection(context, binaries, [*datas, entry], pure=pure)
    assert actual == expected
    assert source.read_text().startswith("Exact upstream license/source notice")


@pytest.mark.parametrize(
    "fault",
    (
        "external",
        "mismatched",
        "file-link",
        "directory-link",
        "runtime-link",
        "BINARY",
        "EXTENSION",
        "SYMLINK",
        "PYMODULE",
        "runtime-destination",
        "lookalike-destination",
        "relative",
        "missing",
    ),
)
def test_notice_exception_does_not_admit_other_sources_or_runtime_entries(
    notice: tuple[MatchedBuildInput, Path], tmp_path: Path, fault: str
) -> None:
    context, source = notice
    binaries, datas, pure = collection(context)
    destination, kind = f"cryoopt-notices/{NOTICE}", "DATA"
    if fault == "external":
        source = tmp_path / "outside/PySide6/licensecomment.txt"
        source.parent.mkdir(parents=True)
        source.write_text("External notice")
    elif fault == "mismatched":
        destination += ".different"
    elif fault in {"file-link", "runtime-link"}:
        target = (
            Path(binaries[0][1])
            if fault == "runtime-link"
            else tmp_path / "external-license.txt"
        )
        if fault == "file-link":
            target.write_text("External notice")
        source.unlink()
        source.symlink_to(target)
    elif fault == "directory-link":
        actual = source.parent.with_name("actual")
        source.parent.rename(actual)
        source.parent.symlink_to(actual)
    elif fault in {"BINARY", "EXTENSION", "SYMLINK", "PYMODULE"}:
        kind = fault
    elif fault == "runtime-destination":
        destination = "PySide6/notices/licensecomment.txt"
    elif fault == "lookalike-destination":
        destination = f"cryoopt-notices-other/{NOTICE}"
    elif fault == "relative":
        source = Path("notices") / NOTICE
    elif fault == "missing":
        source.unlink()
    with pytest.raises(QtRuntimeError):
        verify_qt_collection(
            context, binaries, [*datas, (destination, str(source), kind)], pure=pure
        )


def test_notice_destination_conflicts_are_not_hidden(
    notice: tuple[MatchedBuildInput, Path],
) -> None:
    context, source = notice
    binaries, datas, pure = collection(context)
    destination = f"cryoopt-notices/{NOTICE}"
    entries = [
        (destination, str(source), "DATA"),
        (destination, str(source.with_name("different.txt")), "DATA"),
    ]
    with pytest.raises(QtRuntimeError, match="Conflicting"):
        verify_qt_collection(context, binaries, [*datas, *entries], pure=pure)
