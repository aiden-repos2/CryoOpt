"""Collect source attributions for the Qt modules in the stock macOS build."""

import hashlib
import io
import shutil
import tarfile
import tempfile
from pathlib import Path

from tools.desktop.build_inventory import write_json
from tools.desktop.pyside_source_notices import VERSION, _wheel_versions
from tools.desktop.qtbase_notices import collect_qtbase_notices, portable_inventory

# Compressed size and digest from the Qt 6.11.2 submodule release records.
ARCHIVES = {
    "qtbase": (
        50582668,
        "5b2e00eccaf5a4d8c14134ffa0ea8dfd0a35ae1ffc7f8d87fa4305a1ed23cf22",
    ),
    "qtdeclarative": (
        38780392,
        "215b7b70517e380123eabc6b92243f3c47b6f016a91d126057dbe53551c6b430",
    ),
    "qtimageformats": (
        2050424,
        "cecd8900f34b6550076309bc94f62f828008b633a4239e0a08c86788f41001f8",
    ),
    "qtpositioning": (
        655468,
        "d8cf15ad43a3b1520adac64cec5900028525cf75f01a4c82a0002e7ac1ae7499",
    ),
    "qtserialport": (
        264044,
        "df3a733616444f31b2ecb689218ea1444be91d8628aa3ab8e464c5eb1b17ad8e",
    ),
    "qtsvg": (
        2341860,
        "d594337feca84c26fb67fe87b85e6a5c12fda404b611d905f9d138210c311876",
    ),
    "qttranslations": (
        1691056,
        "021684c1a7937a9fabc3b056a6698ad5978794caf9ac190fd6cc11399e67c014",
    ),
    "qtwebchannel": (
        193460,
        "feb3149758bda887f0c292656194812dd2c227595badc8fbdeb2fb2311c5575f",
    ),
}


def collect_qt_module_notices(archives: Path, notices: Path) -> None:
    versions = _wheel_versions(notices)
    target = notices / "qt-modules"
    target.mkdir()
    for module, (size, digest) in ARCHIVES.items():
        root = f"{module}-everywhere-src-{VERSION}"
        path = archives / f"{root}.tar.xz"
        if path.is_symlink() or not path.is_file() or path.stat().st_size != size:
            raise ValueError(f"Expected pinned Qt source archive: {path.name}")
        with path.open("rb") as source:
            payload = source.read(size + 1)
        if len(payload) != size or hashlib.sha256(payload).hexdigest() != digest:
            raise ValueError(f"Qt source archive digest mismatch: {path.name}")

        with tempfile.TemporaryDirectory() as temporary:
            stage = Path(temporary)
            with tarfile.open(fileobj=io.BytesIO(payload), mode="r:xz") as stream:
                stream.extractall(stage, filter="data")
            collected = stage / "notices"
            collect_qtbase_notices(stage / root, collected)
            record = portable_inventory((collected / "inventory.json").read_bytes())
            if record["version"] != VERSION:
                raise ValueError(f"Unexpected Qt module version for {module}")
            record.update(
                scope="qt_module_source_attribution_superset",
                module=module,
                wheel_versions=versions,
                binary_source_match="not_verified",
                archive={
                    "name": path.name,
                    "sha256": "sha256:" + digest,
                    "bytes": size,
                },
            )
            destination = target / module
            shutil.copytree(collected / "source", destination / "source")
            write_json(destination / "inventory.json", record)
