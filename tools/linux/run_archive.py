"""Check an archived source identity before extracting and testing it in Linux."""

import argparse
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path


def unpack_source(archive: Path, destination: Path, revision: str) -> None:
    with archive.open("rb") as stream:
        embedded = (
            subprocess.run(
                ["git", "get-tar-commit-id"],
                stdin=stream,
                capture_output=True,
                check=True,
            )
            .stdout.decode()
            .strip()
        )
    if embedded != revision:
        raise ValueError("archive commit ID differs from the requested source revision")
    with tarfile.open(archive) as source:
        source.extractall(destination, filter="data")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("python_version", choices=("3.12", "3.13"))
    parser.add_argument("source_revision")
    arguments = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="cryoopt-linux-source-") as temporary:
        root = Path(temporary)
        archive = root / "source.tar"
        with archive.open("wb") as stream:
            shutil.copyfileobj(sys.stdin.buffer, stream)
        source = root / "source"
        unpack_source(archive, source, arguments.source_revision)
        print(
            json.dumps(
                {
                    "source_revision": arguments.source_revision,
                    "execution_context": "Ubuntu Docker container",
                }
            ),
            flush=True,
        )
        return subprocess.run(
            [
                "bash",
                "tools/linux/check.sh",
                arguments.python_version,
                arguments.source_revision,
            ],
            cwd=source,
            check=False,
        ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
