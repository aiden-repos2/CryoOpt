"""Keep fake retained installations under pytest's own temporary tree."""

import tempfile
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def owned_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    create = tempfile.mkdtemp

    def scoped(*, prefix: str) -> str:
        return create(prefix=prefix, dir=tmp_path)

    monkeypatch.setattr(tempfile, "mkdtemp", scoped)
