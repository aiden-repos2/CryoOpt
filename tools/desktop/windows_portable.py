"""Stage the reviewed Windows release files before recording the bundle."""

import json
import shutil
from pathlib import Path

from tools.desktop.build_inventory import file_hash

EXAMPLES = {
    "examples/first_slice/project.json": "First slice.json",
    "examples/golden/gld_010/project.json": "Compare scenarios.json",
}
# The other license texts are listed by path and digest in inventory.json.
RECORDS = {
    "inventory.json",
    "native-files.json",
    "components.tsv",
    "wheels.json",
    "README.txt",
    "Chromium/Chromium-WebEngine-notices.txt",
    "Chromium/mini_chromium-LICENSE.txt",
    "Chromium/qtwebengine-chromium-webengine-6.11.2.spdx",
}


def _add_notices(internal: Path, notices: Path) -> None:
    target = internal / "cryoopt-notices/native-windows"
    if not target.resolve().is_relative_to(internal.parent.resolve()):
        raise ValueError("Windows notice destination escapes the bundle")
    if target.exists():
        raise FileExistsError(target)
    if any(p.is_symlink() or p.is_junction() for p in (notices, *notices.rglob("*"))):
        raise ValueError("Windows notices must not contain links")

    records = json.loads((notices / "native-files.json").read_bytes())
    expected = {row["path"]: "sha256:" + row["sha256"] for row in records}
    actual = {
        path.relative_to(internal).as_posix(): file_hash(path)
        for path in internal.rglob("*")
        if path.suffix.lower() in {".dll", ".pyd", ".exe"} and path.is_file()
    }
    if not actual or len(expected) != len(records) or actual != expected:
        raise ValueError("Windows native files differ from the reviewed inventory")

    inventory = json.loads((notices / "inventory.json").read_bytes())
    texts = inventory["notices"]
    files = {
        p.relative_to(notices).as_posix(): p for p in notices.rglob("*") if p.is_file()
    }
    if files.keys() != texts.keys() | RECORDS:
        raise ValueError("Unexpected or missing Windows notice files")
    if not texts or any(
        name not in files or file_hash(files[name]) != "sha256:" + item["sha256"]
        for name, item in texts.items()
    ):
        raise ValueError("Windows license texts differ from the reviewed inventory")
    for name, path in files.items():
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination)


def prepare_windows_portable(bundle: Path, source: Path, notices: Path) -> None:
    internal = bundle / "_internal"
    _add_notices(internal, notices)
    # Wheel installation records can expose the packager's build paths.
    for dist in internal.glob("*.dist-info"):
        if dist.is_symlink() or dist.is_junction():
            raise ValueError("Windows distribution metadata must not be linked")
        for name in ("DELVEWHEEL", "INSTALLER", "RECORD", "REQUESTED", "WHEEL"):
            (dist / name).unlink(missing_ok=True)
        # These PyPI descriptions contain example home directories. Keep the
        # metadata headers and separate licenses used by the frozen app.
        if dist.name.startswith(("flexparser-", "charset_normalizer-")):
            metadata = dist / "METADATA"
            if not any(p.is_file() for p in dist.rglob("LICENSE*")):
                raise ValueError(f"Missing separate license in {dist.name}")
            headers = (
                metadata.read_bytes().replace(b"\r\n", b"\n").partition(b"\n\n")[0]
            )
            metadata.write_bytes(headers + b"\n\n")
    shutil.copyfile(source / "LICENSE", bundle / "LICENSE.txt")
    shutil.copyfile(
        source / "tools/desktop/WINDOWS_START_HERE.md", bundle / "START_HERE.txt"
    )
    examples = bundle / "Examples"
    examples.mkdir()
    for path, name in EXAMPLES.items():
        shutil.copyfile(source / path, examples / name)
