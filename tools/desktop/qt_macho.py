"""Parse the dependency-bearing load commands of one arm64 Mach-O image."""

import re
from dataclasses import dataclass

_DEPENDENCIES = {
    "LC_LOAD_DYLIB",
    "LC_LOAD_WEAK_DYLIB",
    "LC_REEXPORT_DYLIB",
    "LC_LAZY_LOAD_DYLIB",
    "LC_LOAD_UPWARD_DYLIB",
}


@dataclass(frozen=True)
class MachOLibraries:
    rpaths: tuple[str, ...]
    install_name: str | None
    dependencies: tuple[str, ...]


def parse_libraries(output: str) -> MachOLibraries:
    blocks = re.split(r"(?m)^Load command \d+\s*$", output)
    if len(blocks) == 1:
        raise ValueError("otool returned no Mach-O load commands")
    rpaths: list[str] = []
    identifiers: list[str] = []
    dependencies: list[str] = []
    for block in blocks[1:]:
        commands = re.findall(r"(?m)^\s*cmd (LC_\w+)\s*$", block)
        if len(commands) != 1:
            raise ValueError("otool returned an ambiguous load command")
        command = commands[0]
        if command not in _DEPENDENCIES | {"LC_RPATH", "LC_ID_DYLIB"}:
            if "DYLIB" in command or command.startswith("LC_LOAD"):
                raise ValueError(f"unsupported Mach-O dependency command: {command}")
            continue
        field = "path" if command == "LC_RPATH" else "name"
        values = re.findall(rf"(?m)^\s*{field} (.+) \(offset \d+\)\s*$", block)
        if len(values) != 1 or any(ord(char) < 32 for char in values[0]):
            raise ValueError(f"otool returned an invalid {command} value")
        target = (
            rpaths
            if command == "LC_RPATH"
            else identifiers
            if command == "LC_ID_DYLIB"
            else dependencies
        )
        target.append(values[0])
    if len(identifiers) > 1:
        raise ValueError("Mach-O image has multiple install names")
    if len(rpaths) != len(set(rpaths)):
        raise ValueError("Mach-O image has duplicate search paths")
    return MachOLibraries(
        tuple(rpaths), identifiers[0] if identifiers else None, tuple(dependencies)
    )
