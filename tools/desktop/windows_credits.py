"""Generate Chromium source-tree credits from the pinned Qt Windows sources."""

import argparse
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from tools.desktop import webengine_source_credits as credits
from tools.desktop.build_inventory import file_hash
from tools.desktop.webengine_source_notices import ARCHIVE_NAME, ARCHIVE_SHA256, ROOT

_PREFIX = "src/3rdparty/chromium/"
_GENERATOR = "tools/licenses/licenses.py"
_TOOLS = {
    _GENERATOR,
    "tools/licenses/spdx_writer.py",
    "build/action_helpers.py",
    "build/gn_helpers.py",
    "components/webui/about/resources/about_credits.tmpl",
    "components/webui/about/resources/about_credits_entry.tmpl",
    "components/webui/about/resources/about_credits_reciprocal.tmpl",
}
# Chromium's depfile lists license texts but omits the metadata that selects them.
_METADATA = {
    "README.chromium",
    "README.crashpad",
    "README.v8",
    "README.pdfium",
    "README.angle",
    "additional_readme_paths.json",
}
_LICENSE = re.compile(
    r"licen[sc]e|copying|copyright|notice|patents|credits\.chromium|ftl\.txt|ms-pl\.txt",
    re.I,
)
_HTML = "win-credits.html"
_DEPFILE = "win-credits.d"
# The upstream generator can succeed even when a license file is missing.
_HTML_SHA256 = "sha256:185277ecd089e9c191bd8aa75e142c4b70848ffcd4a1c593920d84f6f6f7ca0d"
_INPUT_SHA256 = (
    "sha256:1d9156276876ecf85eafc1d99cadfe48fcade7e68a718bd25e9677dfde6a0de0"
)


def _extract(archive: Path, root: Path) -> set[str]:
    prefix = ROOT + "/" + _PREFIX
    metadata = set()
    with tarfile.open(archive, "r|xz") as stream:
        for member in stream:
            if not member.isfile() or not member.name.startswith(prefix):
                continue
            name = member.name.removeprefix(prefix)
            leaf = name.rsplit("/", 1)[-1]
            if leaf in _METADATA:
                metadata.add(name)
            # Some Chromium special cases only have GN files in their directory.
            elif (
                name not in _TOOLS
                and not _LICENSE.search(leaf)
                and not re.search(r"third_party/[^/]+/BUILD\.gn$", name)
            ):
                continue
            dest = root / credits.source_path(name)
            dest.parent.mkdir(parents=True, exist_ok=True)
            payload = stream.extractfile(member)
            if payload is None:
                raise ValueError(f"Unreadable Chromium input: {name}")
            with payload, dest.open("xb") as target:
                target.write(payload.read())
    return metadata


def _identity(path: Path) -> dict[str, int | str]:
    return {
        "bytes": path.stat().st_size,
        "sha256": file_hash(path).removeprefix("sha256:"),
    }


def _write(path: Path, data: object) -> None:
    # Hash canonical LF bytes on every host.
    path.write_bytes((json.dumps(data, indent=2, sort_keys=True) + "\n").encode())


def generate(archive: Path, output: Path) -> int:
    if credits.target_os() != "win":
        raise ValueError("Generate Windows credits on Windows")
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    if (
        archive.name != ARCHIVE_NAME
        or archive.is_symlink()
        or file_hash(archive) != ARCHIVE_SHA256
    ):
        raise ValueError("Expected the pinned Qt WebEngine source archive")
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        root = Path(tmp)
        metadata = _extract(archive, root)
        if file_hash(archive) != ARCHIVE_SHA256:
            raise ValueError("WebEngine archive changed during extraction")
        args = [
            _GENERATOR,
            "--target-os",
            "win",
            "--enable-warnings",
            "--depfile",
            _DEPFILE,
            "credits",
            _HTML,
        ]
        subprocess.run(
            [sys.executable, "-E", "-s", "-B", "-X", "utf8", *args],
            cwd=root,
            check=True,
        )
        if file_hash(root / _HTML) != _HTML_SHA256:
            raise ValueError("Unexpected Windows Chromium credits HTML")
        lines = (root / _DEPFILE).read_text(encoding="utf-8").splitlines()[1:]
        licenses = {line.strip().removesuffix("\\").strip() for line in lines} - {
            "build.ninja"
        }
        inventory = {
            _PREFIX + name: _identity(root / credits.source_path(name))
            for name in metadata | _TOOLS | licenses
        }
        pending = root / "records"
        pending.mkdir()
        original, generated, inputs = (pending / name for name in credits.RECORD_FILES)
        _write(inputs, inventory)
        if file_hash(inputs) != _INPUT_SHA256:
            raise ValueError("Unexpected Windows Chromium credits inputs")
        _write(
            original,
            {
                "archive_sha256": ARCHIVE_SHA256.removeprefix("sha256:"),
                "generator_and_template_hashes": {
                    _PREFIX + name: inventory[_PREFIX + name]["sha256"]
                    for name in _TOOLS
                },
            },
        )
        (root / _HTML).rename(pending / _HTML)
        _write(
            generated,
            {
                "command": ["python", *args],
                "returncode": 0,
                "html": {"path": _HTML, **_identity(pending / _HTML)},
                "input_inventory_sha256": _INPUT_SHA256.removeprefix("sha256:"),
                "preserved_input_file_count": len(inventory),
                "license_files": len(licenses),
                "metadata_files": len(metadata),
            },
        )
        credits.credits_inputs(pending, ARCHIVE_SHA256)
        pending.rename(output)
        return len(inventory)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    count = generate(options.archive, options.output)
    print(f"Generated Windows Chromium credits from {count} inputs")
