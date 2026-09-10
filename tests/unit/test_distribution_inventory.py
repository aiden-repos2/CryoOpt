import io
import tarfile
import zipfile
from pathlib import Path

import pytest
from tools.record_distribution_inventory import inventory


def test_inventory_records_exact_wheel_and_source_members(tmp_path: Path) -> None:
    wheel = tmp_path / "test.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("package/data.json", b"{}")
    wheel_record = inventory(wheel, "wheel")
    assert wheel_record["member_count"] == wheel_record["file_count"] == 1
    assert wheel_record["members"][0]["path"] == "package/data.json"
    assert wheel_record["members"][0]["size"] == 2
    assert wheel_record["archive_bytes"] == wheel.stat().st_size

    source = tmp_path / "test.tar.gz"
    with tarfile.open(source, "w:gz") as archive:
        entry = tarfile.TarInfo("package/data.json")
        entry.size = 2
        archive.addfile(entry, io.BytesIO(b"{}"))
    source_record = inventory(source, "sdist")
    assert source_record["members"] == wheel_record["members"]
    assert source_record["archive_bytes"] == source.stat().st_size


def test_inventory_rejects_unsafe_or_duplicate_members(tmp_path: Path) -> None:
    wheel = tmp_path / "bad.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("../outside", b"bad")
    with pytest.raises(ValueError, match="invalid or duplicate"):
        inventory(wheel, "wheel")
