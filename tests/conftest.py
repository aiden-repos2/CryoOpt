from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REFERENCE_PROJECT = ROOT / "examples/first_slice/project.json"


@pytest.fixture
def reference_bytes() -> bytes:
    return REFERENCE_PROJECT.read_bytes()
