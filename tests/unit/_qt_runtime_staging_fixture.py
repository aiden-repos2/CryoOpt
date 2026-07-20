"""Small wheel-shaped files for Qt-free staging tests; no native code is loaded."""

from dataclasses import dataclass
from pathlib import Path

import pytest
from tools.desktop.qt_runtime_staging import RuntimeCopy, prepare_runtime_copy


def write(path: Path, content: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def inventory(root: Path) -> dict[str, bytes | str]:
    return {
        path.relative_to(root).as_posix(): (
            str(path.readlink()) if path.is_symlink() else path.read_bytes()
        )
        for path in sorted(root.rglob("*"))
        if path.is_symlink() or path.is_file()
    }


def distribution(root: Path, name: str, *, suffix: str = "6.11.2") -> Path:
    directory = root / f"{name.replace('-', '_')}-{suffix}.dist-info"
    write(
        directory / "METADATA",
        f"Metadata-Version: 2.1\nName: {name}\nVersion: 6.11.2\n".encode(),
    )
    write(
        directory / "RECORD",
        f"{directory.name}/METADATA,,\n{directory.name}/RECORD,,\n".encode(),
    )
    write(directory / "licenses/LICENSE", f"original {name} notice".encode())
    return directory


@dataclass(frozen=True)
class RuntimeFixture:
    base: Path
    site: Path
    libraries: Path
    cocoa: Path
    offscreen: Path

    def prepare(self) -> RuntimeCopy:
        return prepare_runtime_copy(
            self.site, self.libraries, self.cocoa, self.offscreen
        )


def make_runtime(base: Path) -> RuntimeFixture:
    site, libraries = base / "site-packages", base / "source/lib"
    write(site / "PySide6/__init__.py", b"raise RuntimeError('must not import Qt')\n")
    write(site / "shiboken6/__init__.py", b"raise RuntimeError('must not import')\n")
    write(site / "shiboken6/Shiboken.abi3.so", b"original shiboken extension")
    for name in ("PySide6", "PySide6-Addons", "PySide6-Essentials", "shiboken6"):
        distribution(site, name)
    for name in ("QtCore", "QtGui", "QtWidgets"):
        framework = site / f"PySide6/Qt/lib/{name}.framework"
        write(framework / f"Versions/A/{name}", f"wheel {name}".encode())
        (framework / "Versions/Current").symlink_to("A", target_is_directory=True)
        (framework / name).symlink_to(f"Versions/Current/{name}")
        for relative in ("Resources", "Versions/A/Resources"):
            for resource in ("Info.plist", "PrivacyInfo.xcprivacy"):
                write(
                    framework / relative / resource,
                    f"wheel {name}/{relative}/{resource}".encode(),
                )
        source = libraries / f"{name}.framework/Versions/A"
        write(source / name, f"repaired {name}".encode())
        for resource in ("Info.plist", "PrivacyInfo.xcprivacy"):
            write(
                source / "Resources" / resource,
                f"repaired {name}/{resource}".encode(),
            )
        write(source / "Headers/build-only.h", b"must not be copied")
        write(source / f"{name}.prl", b"must not be copied")
    for relative in (
        "QtWebEngineCore.abi3.so",
        "QtWebEngineWidgets.abi3.so",
        "Qt/lib/QtDBus.framework/Versions/A/QtDBus",
        "Qt/lib/QtNetwork.framework/Versions/A/QtNetwork",
        "Qt/lib/QtQml.framework/Versions/A/QtQml",
        "Qt/lib/QtQuick.framework/Versions/A/QtQuick",
        "Qt/lib/QtWebEngineCore.framework/Versions/A/QtWebEngineCore",
        "Qt/lib/QtWebEngineCore.framework/Helpers/QtWebEngineProcess.app/"
        "Contents/MacOS/QtWebEngineProcess",
        "Qt/resources/qtwebengine_resources.pak",
        "Qt/translations/qtwebengine_locales/en-US.pak",
        "Qt/plugins/imageformats/libqjpeg.dylib",
        "assets/application.svg",
    ):
        write(site / "PySide6" / relative, f"retained {relative}".encode())
    process = site / (
        "PySide6/Qt/lib/QtWebEngineCore.framework/Helpers/QtWebEngineProcess.app/"
        "Contents/MacOS/QtWebEngineProcess"
    )
    process.chmod(0o755)
    for name in ("libqcocoa.dylib", "libqoffscreen.dylib"):
        write(site / "PySide6/Qt/plugins/platforms" / name, f"wheel {name}".encode())
        write(base / "source/plugins" / name, f"repaired {name}".encode())
    write(site / "unrelated.py", b"do not collect unrelated packages")
    return RuntimeFixture(
        base,
        site,
        libraries,
        base / "source/plugins/libqcocoa.dylib",
        base / "source/plugins/libqoffscreen.dylib",
    )


@pytest.fixture
def runtime_fixture(tmp_path: Path) -> RuntimeFixture:
    return make_runtime(tmp_path / "inputs")
