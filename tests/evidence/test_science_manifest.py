import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "docs/science/model_sources.json"


def test_source_register_lists_existing_files_once() -> None:
    register = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert register["evidence_status"] == "not_assessed"
    assert register["review_decision"] == "pending"
    paths = [(ROOT / name).resolve() for name in register["sources"]]
    assert paths and len(paths) == len(set(paths))
    for path in paths:
        assert path.is_relative_to(ROOT)
        assert path.is_file()
