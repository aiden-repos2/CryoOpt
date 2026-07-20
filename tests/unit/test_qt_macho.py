import pytest
from tools.desktop.qt_macho import parse_libraries


@pytest.mark.parametrize(
    "command",
    (
        "LC_LOAD_DYLIB",
        "LC_LOAD_WEAK_DYLIB",
        "LC_REEXPORT_DYLIB",
        "LC_LAZY_LOAD_DYLIB",
        "LC_LOAD_UPWARD_DYLIB",
    ),
)
def test_dependency_commands_and_paths_with_spaces(command: str) -> None:
    image = parse_libraries(f"""/private path/image:
Load command 0
      cmd LC_SEGMENT_64
  cmdsize 72
Load command 1
      cmd LC_RPATH
  cmdsize 112
     path /private build/lib (offset 12)
Load command 2
      cmd LC_ID_DYLIB
  cmdsize 80
     name @rpath/QtCore.framework/Versions/A/QtCore (offset 24)
Load command 3
      cmd {command}
  cmdsize 64
     name /usr/lib/libSystem.B.dylib (offset 24)
""")
    assert image.rpaths == ("/private build/lib",)
    assert image.install_name == "@rpath/QtCore.framework/Versions/A/QtCore"
    assert image.dependencies == ("/usr/lib/libSystem.B.dylib",)


@pytest.mark.parametrize(
    "output",
    (
        "not a Mach-O file",
        "Load command 0\n cmd LC_RPATH\n path /bad\n",
        "Load command 0\n cmd LC_LOAD_DYLIB\n name /bad\x00 (offset 24)\n",
        "Load command 0\n cmd LC_LOAD_DYLINKER\n name /usr/lib/dyld (offset 12)\n",
        "Load command 0\n cmd LC_RPATH\n cmd LC_LOAD_DYLIB\n",
        "Load command 0\n cmd LC_ID_DYLIB\n name a (offset 24)\n"
        "Load command 1\n cmd LC_ID_DYLIB\n name b (offset 24)\n",
        "Load command 0\n cmd LC_RPATH\n path a (offset 12)\n"
        "Load command 1\n cmd LC_RPATH\n path a (offset 12)\n",
    ),
)
def test_malformed_or_ambiguous_output_is_rejected(output: str) -> None:
    with pytest.raises(ValueError):
        parse_libraries(output)
