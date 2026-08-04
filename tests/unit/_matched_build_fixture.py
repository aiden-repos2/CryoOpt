"""Complete small source-runtime records; all binding files are inert bytes."""

from pathlib import Path
from types import SimpleNamespace

from tests.unit._qt_runtime_manifest_fixture import RuntimeFixture, digest
from tools.desktop.matched_build import MatchedBuildInput, prepare_matched_build
from tools.desktop.qt_collection import TocEntry


def add_file(runtime: RuntimeFixture, relative: str, data: bytes) -> Path:
    path = runtime.root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    runtime.files[relative] = {"sha256": digest(data), "bytes": len(data)}
    return path


def make_runtime(root: Path) -> RuntimeFixture:
    runtime = RuntimeFixture(root)
    for package in ("PySide6", "shiboken6"):
        add_file(
            runtime,
            f"python/{package}/__init__.py",
            b"raise RuntimeError('no imports')",
        )
    for name in ("QtNetwork", "QtQuick"):
        relative = f"python/PySide6/Qt/lib/{name}.framework/Versions/A/{name}"
        add_file(runtime, relative, name.encode())
        runtime.providers("frameworks")[name] = {
            "path": relative,
            "sha256": digest(name.encode()),
        }
    for name in ("QtCore", "QtGui", "QtWidgets"):
        framework = f"python/PySide6/Qt/lib/{name}.framework"
        for resource in ("Info.plist", "PrivacyInfo.xcprivacy"):
            add_file(
                runtime,
                f"{framework}/Versions/A/Resources/{resource}",
                resource.encode(),
            )
        relative = f"{framework}/Versions/Current"
        (root / relative).symlink_to("A", target_is_directory=True)
        runtime.files[relative] = {"symlink": "A"}
    framework = "python/PySide6/Qt/lib/QtWebEngineCore.framework/Versions/A"
    for relative in (
        "Resources/qtwebengine_resources.pak",
        "Resources/icudtl.dat",
        "Resources/qtwebengine_locales/en-US.pak",
        "Helpers/QtWebEngineProcess.app/Contents/MacOS/QtWebEngineProcess",
    ):
        add_file(runtime, f"{framework}/{relative}", relative.encode())
    for relative in (
        "Qt/translations/qtbase_en.qm",
        "Qt/qml/module.qml",
        "support/__init__.py",
    ):
        add_file(runtime, f"python/PySide6/{relative}", relative.encode())
    for name in ("PySide6", "PySide6_Addons", "PySide6_Essentials", "shiboken6"):
        directory = f"{name}-6.11.2.dist-info"
        add_file(
            runtime,
            f"python/{directory}/METADATA",
            f"Metadata-Version: 2.1\nName: {name}\nVersion: 6.11.2\n".encode(),
        )
        add_file(
            runtime,
            f"python/{directory}/RECORD",
            f"{directory}/METADATA,,\n{directory}/RECORD,,\n".encode(),
        )
        add_file(runtime, f"python/{directory}/licenses/LICENSE", name.encode())
    runtime.write_inventory()
    runtime.write()
    return runtime


def make_context(root: Path) -> MatchedBuildInput:
    runtime = make_runtime(root / "selected")
    return prepare_matched_build(runtime.path, root / "build")


def qt_info(context: MatchedBuildInput) -> SimpleNamespace:
    package = context.manifest.python_root / "PySide6"
    return SimpleNamespace(
        namespace="PySide6",
        version=[6, 11, 2],
        package_location=package,
        qt_lib_dir=package / "Qt/lib",
        location={
            "PrefixPath": str(package / "Qt"),
            "LibrariesPath": str(package / "Qt/lib"),
            "PluginsPath": str(package / "Qt/plugins"),
            "TranslationsPath": str(package / "Qt/translations"),
            "DataPath": str(package / "Qt"),
            "QmlImportsPath": str(package / "Qt/qml"),
        },
    )


def collection(
    context: MatchedBuildInput,
) -> tuple[list[TocEntry], list[TocEntry], list[TocEntry]]:
    binaries: list[TocEntry] = []
    datas: list[TocEntry] = []
    pure: list[TocEntry] = []
    for path in sorted(context.manifest.python_root.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        destination = path.relative_to(context.manifest.python_root).as_posix()
        if path.suffix == ".py":
            pure.append(
                (
                    destination.removesuffix(".py").replace("/", "."),
                    str(path),
                    "PYMODULE",
                )
            )
        elif path.suffix == ".so":
            binaries.append((destination, str(path), "EXTENSION"))
        elif path.suffix == ".dylib" or path.name.startswith("Qt"):
            binaries.append((destination, str(path), "BINARY"))
        else:
            datas.append((destination, str(path), "DATA"))
    return binaries, datas, pure
