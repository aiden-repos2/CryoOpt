"""Record exact downloaded wheel hashes without fetching or installing packages."""

import argparse
from pathlib import Path

from packaging.utils import parse_wheel_filename

from tools.desktop.build_inventory import file_hash


def wheel_requirements(directory: Path) -> str:
    wheels = sorted(directory.glob("*.whl"))
    if not wheels:
        raise ValueError("wheelhouse contains no wheels")
    packages: dict[str, tuple[str, list[str]]] = {}
    for wheel in wheels:
        name, version, _, _ = parse_wheel_filename(wheel.name)
        previous, hashes = packages.setdefault(str(name), (str(version), []))
        if previous != str(version):
            raise ValueError(f"multiple versions of {name}; use a single build lock")
        hashes.append(file_hash(wheel))
    return "".join(
        f"{name}=={version} " + " ".join(f"--hash={digest}" for digest in hashes) + "\n"
        for name, (version, hashes) in sorted(packages.items())
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheelhouse", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    content = wheel_requirements(arguments.wheelhouse.resolve())
    with arguments.output.open("x", encoding="utf-8") as stream:
        stream.write(content)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
