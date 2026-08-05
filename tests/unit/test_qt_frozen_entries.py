"""All entrypoints reuse early selection without weakening their later checks."""

import sys
from pathlib import Path

import pytest
from tests.unit._qt_entry_fixture import make_entry
from tests.unit._qt_frozen_startup_fixture import frozen_runtime as frozen_runtime
from tests.unit._qt_runtime_bootstrap_fixture import RuntimeFixture
from tests.unit._qt_runtime_bootstrap_fixture import runtime_fixture as runtime_fixture

from cryoopt.gui import qt_runtime_startup
from cryoopt.gui.qt_runtime_records import FROZEN_MANIFEST_RELATIVE


@pytest.mark.parametrize("kind", ("app", "smoke", "recovery"))
@pytest.mark.parametrize("explicit", (False, True))
def test_each_entry_reuses_the_mandatory_selection_before_its_qt_imports(
    frozen_runtime: RuntimeFixture, kind: str, explicit: bool
) -> None:
    selection = qt_runtime_startup.prepare_frozen_runtime()
    record = selection.manifest.root / FROZEN_MANIFEST_RELATIVE
    harness = make_entry(kind, record.parent, frozen_runtime.monkeypatch)
    harness.selection = selection
    assert harness.entry is not None
    frozen_runtime.monkeypatch.setattr(
        harness.entry, "select_runtime", qt_runtime_startup.select_runtime
    )
    assert harness.run(full=explicit) == 0
    assert "prepare" not in harness.events
    assert harness.checks == [(False, False), (True, False), (True, True)]
    assert harness.events.index("verify:desktop") < harness.events.index(
        f"construct:{kind}"
    )


@pytest.mark.parametrize("kind", ("app", "smoke", "recovery"))
def test_changed_mandatory_record_stops_each_entry_before_qt_imports(
    frozen_runtime: RuntimeFixture, kind: str
) -> None:
    selection = qt_runtime_startup.prepare_frozen_runtime()
    record = selection.manifest.root / FROZEN_MANIFEST_RELATIVE
    harness = make_entry(kind, record.parent, frozen_runtime.monkeypatch)
    assert harness.entry is not None
    frozen_runtime.monkeypatch.setattr(
        harness.entry, "select_runtime", qt_runtime_startup.select_runtime
    )
    record.write_text('{"changed": true}\n')
    assert harness.run(full=False) == 2
    assert harness.events == []
    assert harness.checks == []


def test_cached_selection_rejects_app_cocoa_only_flag_before_qt_imports(
    frozen_runtime: RuntimeFixture,
) -> None:
    selection = qt_runtime_startup.prepare_frozen_runtime()
    record = selection.manifest.root / FROZEN_MANIFEST_RELATIVE
    harness = make_entry("app", record.parent, frozen_runtime.monkeypatch)
    assert harness.entry is not None
    frozen_runtime.monkeypatch.setattr(
        harness.entry, "select_runtime", qt_runtime_startup.select_runtime
    )
    frozen_runtime.monkeypatch.setattr(
        sys, "argv", ["CryoOpt", "--cocoa-plugin-manifest", str(Path("cocoa.json"))]
    )
    assert harness.entry.main() == 2
    assert harness.events == []
