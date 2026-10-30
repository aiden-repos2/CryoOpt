"""Package a clean committed source tree for a Windows installation."""

import argparse
import io
import json
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

ROOT_NAME = "CryoOpt-Windows-Trial"
EXCLUDED: frozenset[str] = frozenset()
REQUIRED = frozenset(
    (
        "LICENSE",
        "MANIFEST.in",
        "pyproject.toml",
        "README.md",
        "Run-Windows-Trial.cmd",
        "docs/user/WINDOWS_TRIAL.md",
        "tools/windows/run_trial.py",
        "src/cryoopt/version.py",
    )
)
GENERATED = {
    "START_HERE.txt": (
        b"CryoOpt Windows installation\n\n"
        b"Extract the complete archive into a writable folder.\n"
        b"Read docs/user/WINDOWS_TRIAL.md, then run Run-Windows-Trial.cmd.\n"
        b"The guide covers setup, interactive checks and the results to return.\n"
    ),
}


def _git(source: Path, *arguments: str) -> bytes:
    try:
        result = subprocess.run(
            ["git", "-C", str(source), *arguments], capture_output=True, check=True
        )
    except FileNotFoundError as error:
        raise ValueError("Git is required to prepare the source archive") from error
    except subprocess.CalledProcessError as error:
        detail = error.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(f"Git source inspection failed: {detail}") from error
    return result.stdout


def _relative(name: str) -> str:
    path = PurePosixPath(name)
    reserved = {"con", "prn", "aux", "nul"} | {
        f"{prefix}{index}" for prefix in ("com", "lpt") for index in range(1, 10)
    }
    if (
        not name
        or path.is_absolute()
        or path.as_posix() != name
        or ".." in path.parts
        or path == PurePosixPath(".")
        or any(char in name for char in '\\:*?"<>|')
        or any(ord(char) < 32 for char in name)
        or any(part.endswith((".", " ")) for part in path.parts)
        or any(part.split(".", 1)[0].lower() in reserved for part in path.parts)
        or any(part in {".git", "out", ".venv", "__pycache__"} for part in path.parts)
    ):
        raise ValueError(f"Source path is not portable to Windows: {name}")
    return name


def _source_files(source: Path) -> tuple[str, dict[str, bytes]]:
    revision = _git(source, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    if _git(source, "status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Commit tracked source changes before packaging the trial")
    files: dict[str, bytes] = {}
    with tarfile.open(
        fileobj=io.BytesIO(_git(source, "archive", "--format=tar", revision))
    ) as archive:
        for member in archive:
            if member.isdir():
                continue
            name = _relative(member.name)
            if not member.isfile() or name in files:
                raise ValueError(f"Unsupported or duplicate source entry: {name}")
            stream = archive.extractfile(member)
            if stream is None:
                raise ValueError(f"Source file is unavailable: {name}")
            files[name] = stream.read()
    if missing := REQUIRED - files.keys():
        raise ValueError(
            "Required trial source is missing: " + ", ".join(sorted(missing))
        )
    exclusions = {
        line.removeprefix("exclude ")
        for line in files["MANIFEST.in"].decode("utf-8").splitlines()
        if line.startswith("exclude ")
    }
    if exclusions != EXCLUDED:
        raise ValueError(
            "Review changed source-distribution exclusions before packaging"
        )
    for name in EXCLUDED:
        files.pop(name, None)
    if {"SOURCE_REVISION.txt", *GENERATED} & files.keys():
        raise ValueError("Generated trial filenames collide with source files")
    if _git(source, "rev-parse", "HEAD").decode().strip() != revision or _git(
        source, "status", "--porcelain", "--untracked-files=no"
    ):
        raise ValueError("Source changed during trial preparation")
    return revision, files


def package_trial(source: Path, output: Path) -> dict[str, object]:
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Preserve the existing trial output: {output}")
    revision, files = _source_files(source.resolve())
    files.update(GENERATED)
    files["SOURCE_REVISION.txt"] = (revision + "\n").encode()
    output.mkdir(parents=True, exist_ok=False)
    archive_path = output / f"{ROOT_NAME}.zip"
    entries = []
    with zipfile.ZipFile(
        archive_path, "x", compression=zipfile.ZIP_DEFLATED
    ) as archive:
        for name, payload in sorted(files.items()):
            entry = zipfile.ZipInfo(
                f"{ROOT_NAME}/{name}", date_time=(1980, 1, 1, 0, 0, 0)
            )
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, payload, compress_type=zipfile.ZIP_DEFLATED)
            entries.append(
                {
                    "path": name,
                    "bytes": len(payload),
                }
            )
    with zipfile.ZipFile(archive_path) as saved:
        for name, payload in files.items():
            if saved.read(f"{ROOT_NAME}/{name}") != payload:
                raise ValueError(f"Archive contents differ from source: {name}")
    manifest = {
        "schema_version": 2,
        "source_revision": revision,
        "scope": "Windows source package",
        "excluded_source_files": sorted(EXCLUDED),
        "files": entries,
        "archive": {
            "filename": archive_path.name,
            "bytes": archive_path.stat().st_size,
        },
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", type=Path, default=Path(__file__).resolve().parents[2]
    )
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    try:
        manifest = package_trial(arguments.source, arguments.output)
    except (OSError, ValueError, tarfile.TarError, zipfile.BadZipFile) as error:
        print(str(error), file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "output": str(arguments.output.resolve()),
                "source_revision": manifest["source_revision"],
                "archive": manifest["archive"],
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
