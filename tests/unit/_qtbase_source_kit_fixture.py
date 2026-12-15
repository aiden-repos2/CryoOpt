"""Synthetic source/build/runtime records; neither Git nor Qt is executed."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import pytest
from tests.unit._qt_runtime_manifest_fixture import RuntimeFixture
from tools.desktop import qtbase_source_kit, qtbase_source_kit_records
from tools.desktop.build_inventory import file_hash
from tools.desktop.qtbase_source_kit_records import SourceKitInputs
from tools.desktop.qtbase_source_kit_stage import raw_providers

from cryoopt.gui.cocoa_manifest import QTBASE_REVISION
from cryoopt.gui.qt_runtime_manifest import PATCH_NAMES


def write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


@dataclass
class KitFixture:
    inputs: SourceKitInputs
    destination: Path
    runtime: RuntimeFixture
    inputs_record: dict[str, object]
    stage_record: dict[str, object]
    tracked: list[str]
    git_status: str = ""

    def collect(self) -> Path:
        return qtbase_source_kit.collect_source_kit(self.inputs, self.destination)

    def stage_write(self) -> None:
        inputs = write(
            self.inputs.stage / "stage-inputs.json", json.dumps(self.inputs_record)
        )
        self.stage_record["input_record"] = {
            "path": inputs.name,
            "sha256": file_hash(inputs),
        }
        inventory = self.inputs.stage / "stage-files.json"
        self.stage_record["inventory"] = {
            "path": inventory.name,
            "sha256": file_hash(inventory),
        }
        write(self.inputs.stage / "stage.json", json.dumps(self.stage_record))

    def overlays(self) -> dict[str, dict[str, object]]:
        return cast(
            dict[str, dict[str, object]],
            cast(dict[str, object], self.inputs_record["runtime_inputs"])["overlays"],
        )

    def relocations(self) -> list[dict[str, object]]:
        return cast(list[dict[str, object]], self.stage_record["relocation"])


def make_kit(base: Path, monkeypatch: pytest.MonkeyPatch) -> KitFixture:
    inputs = SourceKitInputs(
        base / "upstream.tar.xz",
        base / "source",
        base / "upstream build",
        base / "cocoa build",
        base / "selected stage",
        base / "patch project",
    )
    archive = write(inputs.archive, "small synthetic archive, never extracted")
    monkeypatch.setattr(qtbase_source_kit, "ARCHIVE_SHA256", file_hash(archive))
    runtime = RuntimeFixture(inputs.stage)
    write(inputs.source / ".tag", QTBASE_REVISION + "\n")
    write(inputs.source / ".cmake.conf", 'set(QT_REPO_MODULE_VERSION "6.11.2")\n')
    for index, name in enumerate(PATCH_NAMES):
        write(
            inputs.patch_project / name,
            f"--- a/src/file{index}.cpp\n+++ b/src/file{index}.cpp\n",
        )
        write(inputs.source / f"src/file{index}.cpp", f"modified source {index}\n")
    for name in ("CMakeLists.txt", "REBUILD_KIT.md", "nested/test.cpp", "helper.h"):
        write(inputs.patch_project / name, f"tracked project {name}\n")
    patches = [
        {
            "name": name,
            "source": str(inputs.patch_project / name),
            "sha256": file_hash(inputs.patch_project / name),
        }
        for name in PATCH_NAMES
    ]
    runtime.record["patches"] = [
        {"name": item["name"], "sha256": item["sha256"]} for item in patches
    ]
    runtime.write()
    files = {name.removeprefix("python/"): item for name, item in runtime.files.items()}
    write(
        inputs.stage / "stage-files.json",
        json.dumps(
            {
                "files": files,
                "bytes": sum(cast(int, item["bytes"]) for item in files.values()),
            }
        ),
    )
    overlays: dict[str, object] = {}
    relocations: list[dict[str, object]] = []
    providers: dict[str, str] = {}
    for relative, raw in raw_providers(inputs).items():
        write(raw, f"original build {relative}")
        before, after = file_hash(raw), file_hash(inputs.stage / "python" / relative)
        overlays[relative] = {"source": str(raw), "sha256": before}
        relocations.append(
            {
                "path": f"python/{relative}",
                "input_sha256": before,
                "output_sha256": after,
            }
        )
        providers[f"python/{relative}"] = after
    for cocoa, build in ((False, inputs.upstream_build), (True, inputs.cocoa_build)):
        values = {
            "CMAKE_HOME_DIRECTORY": str(
                inputs.patch_project if cocoa else inputs.source
            ),
            "CMAKE_BUILD_TYPE": "Release",
            "CMAKE_GENERATOR": "Ninja",
            "CMAKE_OSX_ARCHITECTURES": "arm64",
            "CMAKE_OSX_DEPLOYMENT_TARGET": "13.0",
            "CMAKE_CXX_FLAGS_RELEASE": "-O3 -DNDEBUG" if cocoa else "-DNDEBUG -O2",
        }
        if cocoa:
            values.update(
                {
                    "QTBASE_SOURCE": str(inputs.source),
                    "CRYOOPT_COCOA_REPAIR": "tree-parent",
                    "CMAKE_PREFIX_PATH": str(inputs.upstream_build),
                    **{
                        f"Qt6{name}_DIR": str(
                            inputs.upstream_build / f"lib/cmake/Qt6{name}"
                        )
                        for name in ("Core", "Gui", "Widgets")
                    },
                }
            )
        write(
            build / "CMakeCache.txt",
            "\n".join(f"{k}:STRING={v}" for k, v in values.items()),
        )
        for name in (
            "build.ninja",
            "CMakeFiles/CMakeConfigureLog.yaml",
            ".ninja_log",
            "CMakeFiles/4.4.3/CMakeCXXCompiler.cmake",
            "CMakeFiles/4.4.3/CMakeSystem.cmake",
        ):
            write(build / name, f"historical {cocoa} {name}\n")
    write(inputs.upstream_build / "config.summary", "upstream-only summary\n")
    fixture = KitFixture(
        inputs,
        base / "output kit",
        runtime,
        {
            "schema_version": 1,
            "source_revision": QTBASE_REVISION,
            "patches": patches,
            "runtime_inputs": {"overlays": overlays},
        },
        {
            "schema_version": 1,
            "status": "staged_not_runtime_verified",
            "platform": "darwin",
            "architecture": "arm64",
            "required_qt_version": "6.11.2",
            "python_path": "python",
            "providers": providers,
            "relocation": relocations,
        },
        sorted(
            path.relative_to(inputs.patch_project).as_posix()
            for path in inputs.patch_project.rglob("*")
            if path.is_file()
        ),
    )
    fixture.stage_write()

    def git(project: Path, *arguments: str) -> str:
        assert project == inputs.patch_project
        if arguments[0] == "ls-files":
            return "\0".join(fixture.tracked) + "\0"
        if arguments[0] == "status":
            return fixture.git_status
        assert arguments == ("rev-parse", "HEAD")
        return "b" * 40 + "\n"

    monkeypatch.setattr(qtbase_source_kit_records, "_git", git)
    return fixture


@pytest.fixture
def kit_fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> KitFixture:
    return make_kit(tmp_path, monkeypatch)
