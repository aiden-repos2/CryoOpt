"""Add native notice resources before sealing a matched macOS bundle."""

import shutil
from pathlib import Path

from tools.desktop.macos_native_notices import collect_macos_native_notices


def add_native_notices(bundle: Path, output: Path) -> None:
    bundle = bundle.resolve(strict=True)
    target = bundle / "Contents/Resources/cryoopt-notices/native-macos"
    if not target.parent.is_dir() or target.parent.resolve() != target.parent:
        raise ValueError("Expected a real bundle notice resources directory")
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"Bundled native notices already exist: {target}")
    notices = output / "notices/native-macos"
    collect_macos_native_notices(
        bundle, output / "work/matched_runtime/Analysis-00.toc", notices
    )
    shutil.copytree(notices, target)
