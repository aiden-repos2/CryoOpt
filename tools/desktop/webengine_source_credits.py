"""Bind retained conservative credits to source inputs without running generators."""

import hashlib
import json
import re
import stat
import sys
from pathlib import Path, PurePosixPath

RECORD_FILES = (
    "credits-generation.json",
    "credits-corrected-generation.json",
    "generator-input-inventory.json",
)
_RECORD_LIMIT = 2 * 1024 * 1024
_HTML_LIMIT = 8 * 1024 * 1024
_INPUT_LIMIT = 4096
_GENERATOR = "src/3rdparty/chromium/tools/licenses/licenses.py"


def digest(payload: bytes) -> str:
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def bounded_bytes(path: Path, limit: int) -> bytes:
    if path.is_symlink() or not stat.S_ISREG(path.stat().st_mode):
        raise ValueError(f"WebEngine notice input is not a regular file: {path}")
    with path.open("rb") as stream:
        payload = stream.read(limit + 1)
    if not payload or len(payload) > limit:
        raise ValueError(f"WebEngine notice input has invalid size: {path}")
    return payload


def source_path(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Invalid WebEngine source member path")
    path = PurePosixPath(value)
    if (
        not value
        or not path.parts
        or path.is_absolute()
        or ".." in path.parts
        or "\\" in value
        or path.as_posix() != value
        or len(value) > 1024
    ):
        raise ValueError("Invalid WebEngine source member path")
    return value


def raw_hash(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("Invalid WebEngine source input hash")
    return "sha256:" + value


def notice_path(member: str) -> str:
    """Keep deep Chromium notice trees within Windows copy and extraction limits."""
    if sys.platform == "win32":
        third_party = "src/3rdparty/chromium/third_party/"
        if member.startswith(third_party + "rust/"):
            member = member.removeprefix(third_party)
        elif member == (
            third_party + "devtools-frontend/src/front_end/third_party/"
            "vscode.web-custom-data/package/LICENSE.md"
        ):
            member = "vscode.web-custom-data/LICENSE.md"
    return "source/" + member


def target_os() -> str:
    """Chromium's target name for the native desktop build."""
    return {"darwin": "mac", "win32": "win", "linux": "linux"}[sys.platform]


def credits_inputs(
    source: Path, archive_hash: str
) -> tuple[dict[str, bytes], dict[str, tuple[str, int | None]]]:
    if source.is_symlink() or not source.is_dir():
        raise ValueError("WebEngine source credits directory is invalid")
    payloads = {
        f"credits/{name}": bounded_bytes(source / name, _RECORD_LIMIT)
        for name in RECORD_FILES
    }
    original, generated, inputs = (
        json.loads(payloads[f"credits/{name}"]) for name in RECORD_FILES
    )
    if not all(isinstance(record, dict) for record in (original, generated, inputs)):
        raise ValueError("Invalid WebEngine source credits records")
    if raw_hash(original.get("archive_sha256")) != archive_hash:
        raise ValueError("WebEngine credits archive identity differs")
    command = generated.get("command")
    if (
        generated.get("returncode") != 0
        or not isinstance(command, list)
        or len(command) != 9
        or command[1:6]
        != [
            "tools/licenses/licenses.py",
            "--target-os",
            target_os(),
            "--enable-warnings",
            "--depfile",
        ]
        or command[7] != "credits"
        or not isinstance(command[8], str)
        or generated.get("input_inventory_sha256")
        != digest(payloads["credits/generator-input-inventory.json"])[7:]
        or generated.get("preserved_input_file_count") != len(inputs)
        or not 1 <= len(inputs) <= _INPUT_LIMIT
    ):
        raise ValueError("WebEngine credits generation binding differs")
    html = generated.get("html")
    if not isinstance(html, dict) or not isinstance(html.get("path"), str):
        raise ValueError("Invalid WebEngine credits HTML identity")
    name = Path(html["path"]).name
    if not name.endswith(".html") or name != Path(command[8]).name:
        raise ValueError("WebEngine credits HTML path differs from command")
    payload = bounded_bytes(source / name, _HTML_LIMIT)
    if raw_hash(html.get("sha256")) != digest(payload) or html.get("bytes") != len(
        payload
    ):
        raise ValueError("WebEngine credits HTML changed")
    payloads["credits/chromium-credits.html"] = payload
    wanted: dict[str, tuple[str, int | None]] = {}
    for relative, item in inputs.items():
        relative = source_path(relative)
        if (
            not isinstance(item, dict)
            or type(item.get("bytes")) is not int
            or not 0 < item["bytes"] <= _HTML_LIMIT
        ):
            raise ValueError("Invalid WebEngine credits source input")
        wanted[relative] = (raw_hash(item.get("sha256")), item["bytes"])
    generator_inputs = original.get("generator_and_template_hashes")
    required = {
        _GENERATOR,
        *(
            "src/3rdparty/chromium/components/webui/about/resources/" + name
            for name in (
                "about_credits.tmpl",
                "about_credits_entry.tmpl",
                "about_credits_reciprocal.tmpl",
            )
        ),
    }
    if (
        not isinstance(generator_inputs, dict)
        or not required <= generator_inputs.keys()
        or len(generator_inputs) > 32
    ):
        raise ValueError("WebEngine credits generator identity is missing")
    for relative, value in generator_inputs.items():
        relative, hashed = source_path(relative), raw_hash(value)
        if relative in wanted and wanted[relative][0] != hashed:
            raise ValueError("WebEngine credits generator inputs disagree")
        wanted.setdefault(relative, (hashed, None))
    return payloads, wanted
