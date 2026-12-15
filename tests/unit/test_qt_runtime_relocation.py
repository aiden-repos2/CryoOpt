import subprocess
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from tools.desktop import qt_runtime_relocation as relocation
from tools.desktop.qt_macho import MachOLibraries

SYSTEM = "/usr/lib/libSystem.B.dylib"
BUILD = "/private Qt build/lib"
PROVIDERS = (
    "python/PySide6/Qt/lib/QtCore.framework/Versions/A/QtCore",
    "python/PySide6/Qt/lib/QtGui.framework/Versions/A/QtGui",
    "python/PySide6/Qt/lib/QtWidgets.framework/Versions/A/QtWidgets",
    "python/PySide6/Qt/plugins/platforms/libqcocoa.dylib",
    "python/PySide6/Qt/plugins/platforms/libqoffscreen.dylib",
)


def framework(name: str) -> str:
    return f"@rpath/{name}.framework/Versions/A/{name}"


def load_commands(image: MachOLibraries) -> str:
    commands = [("LC_RPATH", "path", value) for value in image.rpaths]
    if image.install_name is not None:
        commands.append(("LC_ID_DYLIB", "name", image.install_name))
    commands.extend(("LC_LOAD_DYLIB", "name", value) for value in image.dependencies)
    return "image:\n" + "".join(
        f"Load command {number}\n cmd {command}\n {field} {value} (offset 24)\n"
        for number, (command, field, value) in enumerate(commands)
    )


class NativeTools:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.paths = tuple(root / relative for relative in PROVIDERS)
        self.images: dict[Path, MachOLibraries] = {}
        self.calls: list[list[str]] = []
        self.fail_verify = False
        self.retain_bad_rpath = False
        names = ("QtCore", "QtGui", "QtWidgets", None, None)
        for path, name in zip(self.paths, names, strict=True):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(path.name.encode())
            dependencies = [SYSTEM]
            if name != "QtCore":
                dependencies.append(framework("QtCore"))
            if name == "QtGui":
                dependencies.append(framework("QtDBus"))
            self.images[path] = MachOLibraries(
                () if name == "QtCore" else (BUILD,),
                framework(name) if name else None,
                tuple(dependencies),
            )
        dbus = root / "python/PySide6/Qt/lib/QtDBus.framework/Versions/A/QtDBus"
        dbus.parent.mkdir(parents=True)
        dbus.write_bytes(b"retained wheel DBus")

    def run(self, command: list[str], **kwargs: object) -> SimpleNamespace:
        assert kwargs == {
            "check": True,
            "capture_output": True,
            "text": True,
            "timeout": 30,
        }
        self.calls.append(command)
        path = Path(command[-1])
        image = self.images[path]
        if command[0] == "/usr/bin/otool":
            assert command[1:4] == ["-arch", "arm64", "-l"]
            return SimpleNamespace(stdout=load_commands(image))
        if command[0] == "/usr/bin/install_name_tool":
            operation, value = command[1:3]
            rpaths = (
                tuple(item for item in image.rpaths if item != value)
                if operation == "-delete_rpath"
                else (*image.rpaths, value)
            )
            self.images[path] = replace(image, rpaths=rpaths)
        elif command[1] == "--force":
            assert command[:-1] == ["/usr/bin/codesign", "--force", "--sign", "-"]
            path.write_bytes(path.read_bytes() + b" signed")
            if self.retain_bad_rpath:
                self.images[path] = replace(image, rpaths=(BUILD,))
        else:
            assert command[:-1] == ["/usr/bin/codesign", "--verify"]
            if self.fail_verify:
                raise subprocess.CalledProcessError(1, command, stderr="bad signature")
        return SimpleNamespace(stdout="")


@pytest.fixture
def native(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> NativeTools:
    tools = NativeTools(tmp_path / "private stage")
    monkeypatch.setattr(subprocess, "run", tools.run)
    return tools


def test_exact_relocation_and_complete_command_records(native: NativeTools) -> None:
    records = relocation.relocate_providers(native.root, native.paths)
    assert len(records) == 5
    assert all(call[0] == "/usr/bin/otool" for call in native.calls[:5])
    for path, record in zip(native.paths, records, strict=True):
        desired = "@loader_path/../../lib" if path.suffix else "@loader_path/../../../"
        assert record["path"] == path.relative_to(native.root).as_posix()
        assert record["input_sha256"] != record["output_sha256"]
        assert record["rpaths_after"] == [desired]
        assert record["commands"] == [
            call for call in native.calls if call[-1] == str(path)
        ]
        assert ["/usr/bin/codesign", "--verify", str(path)] in record["commands"]
        assert record["commands"][-1][:4] == ["/usr/bin/otool", "-arch", "arm64", "-l"]
    dependencies = records[1]["dependencies"]
    assert isinstance(dependencies, list)
    assert framework("QtDBus") in dependencies
    assert records[0]["rpaths_before"] == []


def test_already_relocated_files_are_signed_without_rpath_edits(
    native: NativeTools,
) -> None:
    for path, image in native.images.items():
        desired = "@loader_path/../../lib" if path.suffix else "@loader_path/../../../"
        native.images[path] = replace(image, rpaths=(desired,))
    relocation.relocate_providers(native.root, native.paths)
    assert not any(call[0].endswith("install_name_tool") for call in native.calls)


@pytest.mark.parametrize(
    "dependency",
    (
        "/private Qt build/lib/QtCore.framework/Versions/A/QtCore",
        "@executable_path/QtCore",
        "@loader_path/QtCore",
        "@rpath/../outside",
        "@rpath/missing",
        "@rpath//QtCore",
        "/usr/lib/../private/library",
    ),
)
def test_unresolved_or_unsafe_dependency_prevents_all_changes(
    native: NativeTools, dependency: str
) -> None:
    path = native.paths[-1]
    native.images[path] = replace(native.images[path], dependencies=(dependency,))
    before = {path: path.read_bytes() for path in native.paths}
    with pytest.raises(ValueError):
        relocation.relocate_providers(native.root, native.paths)
    assert all(call[0] == "/usr/bin/otool" for call in native.calls)
    assert before == {path: path.read_bytes() for path in native.paths}


@pytest.mark.parametrize(
    "index,identifier",
    (
        (0, None),
        (1, framework("QtCore")),
        (3, framework("QtGui")),
    ),
)
def test_wrong_install_name_prevents_changes(
    native: NativeTools, index: int, identifier: str | None
) -> None:
    path = native.paths[index]
    native.images[path] = replace(native.images[path], install_name=identifier)
    with pytest.raises(ValueError, match="install name"):
        relocation.relocate_providers(native.root, native.paths)
    assert all(call[0] == "/usr/bin/otool" for call in native.calls)


@pytest.mark.parametrize("kind", ("symlink", "hardlink", "directory", "missing"))
def test_providers_must_be_private_regular_files(
    native: NativeTools, kind: str
) -> None:
    path = native.paths[-1]
    original = native.root / "original"
    path.rename(original)
    if kind == "symlink":
        path.symlink_to(original)
    elif kind == "hardlink":
        path.hardlink_to(original)
    elif kind == "directory":
        path.mkdir()
    with pytest.raises(ValueError):
        relocation.relocate_providers(native.root, native.paths)
    assert original.read_bytes() == b"libqoffscreen.dylib"
    assert all(call[0] == "/usr/bin/otool" for call in native.calls)


@pytest.mark.parametrize("kind", ("subset", "duplicate", "extra"))
def test_only_the_complete_five_path_set_is_allowed(
    native: NativeTools, kind: str
) -> None:
    paths = {
        "subset": native.paths[:-1],
        "duplicate": (*native.paths[:-1], native.paths[0]),
        "extra": (*native.paths, native.root / "other"),
    }[kind]
    with pytest.raises(ValueError, match="exactly the five"):
        relocation.relocate_providers(native.root, paths)
    assert not native.calls


def test_external_dependency_symlink_is_rejected(native: NativeTools) -> None:
    dependency = native.root / "python/PySide6/Qt/lib/escaped"
    original = native.root / "original dependency"
    original.write_bytes(b"outside Qt lib")
    dependency.symlink_to(original)
    path = native.paths[-1]
    native.images[path] = replace(native.images[path], dependencies=("@rpath/escaped",))
    with pytest.raises(ValueError, match="escapes"):
        relocation.relocate_providers(native.root, native.paths)
    assert all(call[0] == "/usr/bin/otool" for call in native.calls)


def test_signing_failure_has_no_success_result(native: NativeTools) -> None:
    native.fail_verify = True
    with pytest.raises(subprocess.CalledProcessError):
        relocation.relocate_providers(native.root, native.paths)
    assert not any(
        call[0].endswith("codesign")
        for call in native.calls
        if call[-1] == str(native.paths[1])
    )


def test_post_relocation_paths_are_verified(native: NativeTools) -> None:
    native.retain_bad_rpath = True
    with pytest.raises(ValueError, match="unexpected paths"):
        relocation.relocate_providers(native.root, native.paths)
