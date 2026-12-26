import os
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import pytest

from cryoopt.gui.project_actions import ProjectActions
from cryoopt.gui.recovery_store import make_recovery, read_recovery, write_draft

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows path semantics")


def test_open_mixed_case_draft_uses_recovery(tmp_path: Path) -> None:
    path = tmp_path / "Lab run.CRYODRAFT"
    window = Mock()
    ProjectActions(window).open_path(str(path))
    window.recovery.open_draft.assert_called_once_with(str(path))
    window.jobs.start.assert_not_called()


def test_save_mixed_case_draft_preserves_invalid_text(tmp_path: Path) -> None:
    path = tmp_path / "Lab run.CryoDraft"
    record = make_recovery(str(uuid4()), b'{"temperature":"1e-"}', None, None)
    write_draft(path, record, overwrite=True)
    assert read_recovery(path) == record
    with pytest.raises(ValueError, match="extension"):
        write_draft(path.with_suffix(".cryodraft.json"), record, overwrite=True)
