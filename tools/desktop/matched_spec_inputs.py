"""Checked arguments and runtime-hook ordering for the matched specification."""

import argparse
import re
from collections.abc import Sequence
from pathlib import Path

from cryoopt.gui.qt_runtime_records import object_fields, read_json
from tools.desktop.matched_build import MatchedBuildInput, load_build_record


def spec_inputs(
    argv: list[str],
) -> tuple[MatchedBuildInput, Path, Path, tuple[str, ...]]:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-record", type=Path, required=True)
    arguments = parser.parse_args(argv[1:])
    record = arguments.build_record.resolve(strict=True)
    context = load_build_record(record)
    output = context.manifest.root.parent
    snapshot = output / "source"
    if record != output / "qt-build-record.json" or Path(argv[0]).resolve() != (
        snapshot / "tools/desktop/matched_runtime.spec"
    ):
        raise ValueError("Matched specification must use its own build record")
    data = object_fields(
        read_json(output / "qt-build-packages.json", 128 * 1024),
        {"packages"},
        "Build package list",
    )["packages"]
    if (
        not isinstance(data, list)
        or not data
        or len(data) > 512
        or any(
            not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name)
            for name in data
        )
        or len(data) != len(set(data))
    ):
        raise ValueError("Matched build package list must contain unique names")
    return context, snapshot, output, tuple(data)


def verify_runtime_hook_order(
    scripts: Sequence[tuple[str, str, str]], expected_hook: Path
) -> None:
    paths = [Path(source).resolve() for _, source, _ in scripts]
    if paths.count(expected_hook.resolve()) != 1:
        raise ValueError(
            "Matched build requires its early Qt runtime hook exactly once"
        )
    stock = [
        index for index, path in enumerate(paths) if path.name == "pyi_rth_pyside6.py"
    ]
    if len(stock) != 1 or paths.index(expected_hook.resolve()) >= stock[0]:
        raise ValueError("Matched runtime hook must precede the stock PySide hook")


def privacy_data(context: MatchedBuildInput) -> list[tuple[str, str]]:
    entries = []
    for name in ("QtCore", "QtGui", "QtWidgets"):
        relative = Path(f"PySide6/Qt/lib/{name}.framework/Versions/A/Resources")
        path = context.manifest.python_root / relative / "PrivacyInfo.xcprivacy"
        if not path.is_file() or path.resolve() != path:
            raise ValueError(f"Missing canonical staged privacy manifest: {name}")
        entries.append((str(path), relative.as_posix()))
    return entries
