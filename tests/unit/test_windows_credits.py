import hashlib
import io
import json
import tarfile
from pathlib import Path

import pytest
from tools.desktop import webengine_source_credits as credits
from tools.desktop import windows_credits as windows
from tools.desktop.build_inventory import file_hash
from tools.desktop.webengine_source_notices import ARCHIVE_NAME, ROOT


@pytest.fixture
def source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(credits, "target_os", lambda: "win")
    archive = tmp_path / ARCHIVE_NAME
    files = dict.fromkeys(windows._TOOLS, b"fixture")
    files[windows._GENERATOR] = (
        b"import sys\nfrom pathlib import Path\n"
        b"assert sys.argv[1:3] == ['--target-os', 'win']\n"
        b"assert Path('third_party/spirv/BUILD.gn').is_file()\n"
        b"Path(sys.argv[5]).write_bytes(b'out:\\n LICENSE \\\\\\n build.ninja\\n')\n"
        b"Path(sys.argv[7]).write_bytes(b'credits')\n"
    )
    files.update(
        {
            "third_party/spirv/BUILD.gn": b"build",
            "LICENSE": b"terms",
            "README.chromium": b"metadata",
            "additional_readme_paths.json": b"[]",
        }
    )
    inventory = {}
    with tarfile.open(archive, "w:xz") as stream:
        for name, payload in files.items():
            relative = windows._PREFIX + name
            member = tarfile.TarInfo(f"{ROOT}/{relative}")
            member.size = len(payload)
            stream.addfile(member, io.BytesIO(payload))
            if name.endswith("BUILD.gn"):
                continue
            inventory[relative] = {
                "bytes": len(payload),
                "sha256": hashlib.sha256(payload).hexdigest(),
            }
    raw = (json.dumps(inventory, indent=2, sort_keys=True) + "\n").encode()
    monkeypatch.setattr(windows, "ARCHIVE_SHA256", file_hash(archive))
    monkeypatch.setattr(windows, "_INPUT_SHA256", credits.digest(raw))
    monkeypatch.setattr(windows, "_HTML_SHA256", credits.digest(b"credits"))
    return archive


def test_windows_records_are_bound_and_portable(source: Path, tmp_path: Path) -> None:
    output = tmp_path / "credits"
    assert windows.generate(source, output) == 10
    records, inputs = credits.credits_inputs(output, file_hash(source))
    assert len(inputs) == 10
    assert {p.name for p in output.iterdir()} == {
        *credits.RECORD_FILES,
        "win-credits.html",
    }
    generated = json.loads(records["credits/credits-corrected-generation.json"])
    assert generated["command"][0] == "python"
    assert generated["metadata_files"] == 2
    assert generated["license_files"] == 1
    with pytest.raises(FileExistsError):
        windows.generate(source, output)


@pytest.mark.parametrize("pin", ["ARCHIVE_SHA256", "_HTML_SHA256", "_INPUT_SHA256"])
def test_mismatch_leaves_no_output(
    source: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pin: str
) -> None:
    monkeypatch.setattr(windows, pin, credits.digest(b"mismatch"))
    if pin == "ARCHIVE_SHA256":
        monkeypatch.setattr(
            windows, "_extract", lambda *_: pytest.fail("read bad archive")
        )
    with pytest.raises(ValueError, match=r"pinned|Unexpected"):
        windows.generate(source, tmp_path / "credits")
    assert list(tmp_path.iterdir()) == [source]
