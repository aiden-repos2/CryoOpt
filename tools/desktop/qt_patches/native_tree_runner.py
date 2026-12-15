"""Supervise one isolated source-built Qt regression using LLDB's Python API."""

import hashlib
import json
import os
import time
import traceback
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from importlib import import_module
from pathlib import Path
from typing import Any

# Xcode supplies the debugger module when LLDB loads this file.
lldb = import_module("lldb")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def command(debugger: Any, text: str) -> None:
    response = lldb.SBCommandReturnObject()
    debugger.GetCommandInterpreter().HandleCommand(text, response)
    if not response.Succeeded():
        raise RuntimeError(response.GetError() or "Debugger setting failed: " + text)


def stopped_threads(process: Iterable[Any]) -> list[dict[str, object]]:
    records = []
    for thread in process:
        if thread.GetStopReason() in (lldb.eStopReasonNone, lldb.eStopReasonInvalid):
            continue
        frames = []
        for index in range(min(thread.GetNumFrames(), 40)):
            frame = thread.GetFrameAtIndex(index)
            frames.append(
                {
                    "function": frame.GetFunctionName(),
                    "pc": hex(frame.GetPC()),
                    "module": frame.GetModule().GetFileSpec().GetFilename(),
                    "file_address": hex(frame.GetPCAddress().GetFileAddress()),
                }
            )
        records.append({"reason": thread.GetStopReason(), "frames": frames})
    return records


def verify_events(
    result: dict[str, Any],
    output: Path,
    providers: dict[str, Path],
    expected_cases: Sequence[str],
) -> None:
    events: list[dict[str, Any]] = [
        json.loads(line) for line in (output / "stdout.jsonl").read_text().splitlines()
    ]
    result["events"] = events
    started: dict[str, Any] = next(
        (item for item in events if item.get("event") == "started"), {}
    )
    matches = {}
    for key, provider in providers.items():
        loaded = started.get(key, "")
        matches[key] = (
            bool(loaded)
            and Path(loaded).resolve() == provider.resolve()
            and digest(provider) == result["provider_sha256"][key]
        )
    result["loaded_images_match"] = matches
    passed = [item["case"] for item in events if item.get("event") == "passed"]
    complete = {"event": "completed", "cases": len(expected_cases), "status": "passed"}
    if (
        result["exit_status"] == 0
        and all(matches.values())
        and started.get("platform") == "cocoa"
        and started.get("qt") == "6.11.2"
        and passed == list(expected_cases)
        and events[-1:] == [complete]
        and not any(item.get("event") == "failed" for item in events)
    ):
        result["status"] = "passed"


def run(
    debugger: Any,
    repair_root: str | Path,
    output_name: str,
    executable_name: str,
    expected_cases: Sequence[str],
    arguments: Sequence[str] = (),
) -> None:
    root = Path(repair_root).resolve(strict=True)
    for name in (output_name, executable_name):
        if not name or not all(char.isalnum() or char in "_-" for char in name):
            raise ValueError("Use a single diagnostic directory or executable name")
    if not expected_cases or len(set(expected_cases)) != len(expected_cases):
        raise ValueError("Require a nonempty list of distinct expected cases")
    build = root / "read-regression-build"
    executable = build / executable_name
    providers = {"cocoa_image": build / "plugins/platforms/libqcocoa.dylib"}
    for short in ("Core", "Gui", "Widgets"):
        providers[f"qt{short.lower()}_image"] = (
            root / f"qtbase-read-build/lib/Qt{short}.framework/Versions/A/Qt{short}"
        )
    result: dict[str, Any] = {
        "status": "failed",
        "started_utc": datetime.now(UTC).isoformat(),
        "launch_count": 0,
        "executable_sha256": digest(executable),
        "expected_images": {key: str(path) for key, path in providers.items()},
        "provider_sha256": {key: digest(path) for key, path in providers.items()},
    }
    output = root / output_name
    output.mkdir(exist_ok=False)
    process = None
    listener = lldb.SBListener("cryoopt.cocoa.tree.regression")
    try:
        debugger.SetAsync(True)
        command(debugger, "settings set target.disable-aslr false")
        command(debugger, "settings set target.inherit-env false")
        command(debugger, "settings set target.detach-on-error false")
        command(debugger, "settings set target.process.interrupt-timeout 5")
        target = debugger.CreateTarget(str(executable))
        if not target.IsValid():
            raise RuntimeError("Cannot create native regression target")
        breakpoint = target.BreakpointCreateByName("objc_exception_throw")
        if not breakpoint.IsValid():
            raise RuntimeError("Cannot set Objective-C exception breakpoint")
        launch = lldb.SBLaunchInfo(list(arguments))
        launch.SetExecutableFile(lldb.SBFileSpec(str(executable)), True)
        launch.SetWorkingDirectory(str(output))
        launch.SetListener(listener)
        launch.SetLaunchFlags(lldb.eLaunchFlagDebug)
        environment = {
            name: os.environ[name]
            for name in (
                "HOME",
                "USER",
                "LOGNAME",
                "TMPDIR",
                "LANG",
                "__CF_USER_TEXT_ENCODING",
            )
            if name in os.environ
        }
        environment.update(
            {
                "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
                "QT_QPA_PLATFORM": "cocoa",
                "QT_PLUGIN_PATH": str(build / "plugins"),
                "QT_DEBUG_PLUGINS": "1",
                "QT_LOGGING_RULES": "qt.accessibility.cache.debug=true",
            }
        )
        launch.SetEnvironmentEntries(
            [f"{key}={value}" for key, value in environment.items()], False
        )
        for fd, path, reading in (
            (0, Path("/dev/null"), True),
            (1, output / "stdout.jsonl", False),
            (2, output / "stderr.log", False),
        ):
            if not launch.AddOpenFileAction(fd, str(path), reading, not reading):
                raise RuntimeError("Could not configure diagnostic output")
        error = lldb.SBError()
        result["launch_count"] = 1
        process = target.Launch(launch, error)
        result["launch_error"] = str(error)
        if error.Fail() or not process.IsValid():
            raise RuntimeError("Native regression launch failed: " + str(error))
        result["pid"] = process.GetProcessID()
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            event = lldb.SBEvent()
            if not listener.WaitForEvent(
                1, event
            ) or not lldb.SBProcess.EventIsProcessEvent(event):
                continue
            state = lldb.SBProcess.GetStateFromEvent(event)
            if state == lldb.eStateExited:
                result["exit_status"] = process.GetExitStatus()
                result["exception_breakpoint_locations"] = (
                    breakpoint.GetNumResolvedLocations()
                )
                verify_events(result, output, providers, expected_cases)
                if not result["exception_breakpoint_locations"]:
                    result["status"] = "failed"
                break
            if state in (lldb.eStateStopped, lldb.eStateCrashed):
                if lldb.SBProcess.GetRestartedFromEvent(event):
                    continue
                result["exception_breakpoint_locations"] = (
                    breakpoint.GetNumResolvedLocations()
                )
                result["stopped_threads"] = stopped_threads(process)
                break
        else:
            result["error"] = "Native regression exceeded 60 seconds"
            result["interrupt_error"] = str(process.Stop())
            interrupt_deadline = time.monotonic() + 5
            while process.GetState() not in (lldb.eStateStopped, lldb.eStateExited):
                if time.monotonic() >= interrupt_deadline:
                    break
                listener.WaitForEvent(1, lldb.SBEvent())
            if process.GetState() == lldb.eStateStopped:
                result["stopped_threads"] = stopped_threads(process)
    except Exception as error:
        result["error"] = str(error)
        result["traceback"] = traceback.format_exc()
    finally:
        if process is not None and process.IsValid():
            result["state_before_cleanup"] = process.GetState()
            if process.GetState() not in (
                lldb.eStateExited,
                lldb.eStateDetached,
                lldb.eStateInvalid,
            ):
                result["termination_error"] = str(process.Kill())
                deadline = time.monotonic() + 5
                while (
                    process.GetState() != lldb.eStateExited
                    and time.monotonic() < deadline
                ):
                    listener.WaitForEvent(1, lldb.SBEvent())
            result["terminal_state"] = process.GetState()
            if process.GetState() != lldb.eStateExited:
                result["status"] = "failed"
        result["finished_utc"] = datetime.now(UTC).isoformat()
        with (output / "result.json").open("x") as stream:
            json.dump(result, stream, indent=2)
        print(json.dumps(result, indent=2), flush=True)
