import runpy
import sys
from pathlib import Path
from types import ModuleType

import pytest

from cryoopt.gui import app


@pytest.mark.parametrize(
    "flag,expected",
    (
        (None, "normal"),
        ("--bundle-smoke", "smoke"),
        ("--bundle-recovery-check", "recovery"),
    ),
)
def test_recovery_dispatch_leaves_normal_and_smoke_startup_unchanged(
    monkeypatch: pytest.MonkeyPatch, flag: str | None, expected: str
) -> None:
    calls: list[tuple[str, list[str]]] = []

    def normal() -> int:
        calls.append(("normal", []))
        return 7

    def smoke(arguments: list[str]) -> int:
        calls.append(("smoke", arguments))
        return 7

    def recovery(arguments: list[str]) -> int:
        calls.append(("recovery", arguments))
        return 7

    for name, function in (("smoke_runtime", smoke), ("recovery_runtime", recovery)):
        module = ModuleType("tools.desktop." + name)
        module.__dict__["main"] = function
        monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setattr(app, "main", normal)
    arguments = [] if flag is None else [flag, "--phase", "prepare"]
    monkeypatch.setattr(sys, "argv", ["CryoOpt", *arguments])
    path = Path(__file__).resolve().parents[2] / "tools/desktop/launcher.py"
    with pytest.raises(SystemExit) as exit_result:
        runpy.run_path(str(path), run_name="__main__")
    assert exit_result.value.code == 7
    assert calls == [(expected, [] if flag is None else arguments[1:])]
