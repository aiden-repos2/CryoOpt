"""Own one Windows diagnostic and its descendants with a native Job Object."""

import ctypes as ct
import subprocess
import sys
from ctypes import c_int32, c_uint32, c_void_p

CREATE_SUSPENDED = 0x00000004


class Accounting(ct.Structure):
    _fields_ = [
        ("times", ct.c_int64 * 4),
        ("faults", c_uint32),
        ("total", c_uint32),
        ("active", c_uint32),
        ("terminated", c_uint32),
    ]


class ThreadEntry(ct.Structure):
    _fields_ = [
        ("size", c_uint32),
        ("usage", c_uint32),
        ("tid", c_uint32),
        ("pid", c_uint32),
        ("priority", c_int32),
        ("delta", c_int32),
        ("flags", c_uint32),
    ]


def _kernel() -> ct.CDLL:
    if sys.platform != "win32":
        raise RuntimeError("Windows jobs require a native Windows process")
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    signatures = {
        "CreateJobObjectW": (c_void_p, [c_void_p, ct.c_wchar_p]),
        "OpenProcess": (c_void_p, [c_uint32, c_int32, c_uint32]),
        "AssignProcessToJobObject": (c_int32, [c_void_p, c_void_p]),
        "QueryInformationJobObject": (
            c_int32,
            [c_void_p, c_int32, c_void_p, c_uint32, c_void_p],
        ),
        "TerminateJobObject": (c_int32, [c_void_p, c_uint32]),
        "CreateToolhelp32Snapshot": (c_void_p, [c_uint32, c_uint32]),
        "Thread32First": (c_int32, [c_void_p, ct.POINTER(ThreadEntry)]),
        "Thread32Next": (c_int32, [c_void_p, ct.POINTER(ThreadEntry)]),
        "OpenThread": (c_void_p, [c_uint32, c_int32, c_uint32]),
        "ResumeThread": (c_uint32, [c_void_p]),
        "CloseHandle": (c_int32, [c_void_p]),
    }
    for name, (result, arguments) in signatures.items():
        function = getattr(kernel, name)
        function.restype, function.argtypes = result, arguments
    return kernel


def _last_error() -> OSError:
    if sys.platform != "win32":
        raise RuntimeError("Windows error codes require a Windows process")
    return ct.WinError(ct.get_last_error())


def _check(value: int | None) -> int:
    if not value:
        raise _last_error()
    return value


def _resume(kernel: ct.CDLL, pid: int) -> None:
    snapshot = kernel.CreateToolhelp32Snapshot(0x00000004, 0)
    if snapshot == c_void_p(-1).value:
        raise _last_error()
    _check(snapshot)
    try:
        entry = ThreadEntry(size=ct.sizeof(ThreadEntry))
        available = kernel.Thread32First(snapshot, ct.byref(entry))
        while available:
            if entry.pid == pid:
                thread = _check(kernel.OpenThread(0x0002, False, entry.tid))
                try:
                    if kernel.ResumeThread(thread) == 0xFFFFFFFF:
                        raise _last_error()
                finally:
                    kernel.CloseHandle(thread)
                return
            available = kernel.Thread32Next(snapshot, ct.byref(entry))
        raise RuntimeError("The suspended diagnostic's main thread was not found")
    finally:
        kernel.CloseHandle(snapshot)


class WindowsJob:
    def __init__(self) -> None:
        self.kernel = _kernel()
        self.handle: int | None = _check(self.kernel.CreateJobObjectW(None, None))

    def attach_and_resume(self, process: subprocess.Popen[bytes]) -> None:
        # The child cannot create helpers before it belongs to our job.
        handle = _check(self.kernel.OpenProcess(0x0101, False, process.pid))
        try:
            _check(self.kernel.AssignProcessToJobObject(self.handle, handle))
        finally:
            self.kernel.CloseHandle(handle)
        _resume(self.kernel, process.pid)

    def empty(self) -> bool:
        accounting = Accounting()
        _check(
            self.kernel.QueryInformationJobObject(
                self.handle, 1, ct.byref(accounting), ct.sizeof(accounting), None
            )
        )
        return int(accounting.active) == 0

    def terminate(self) -> None:
        _check(self.kernel.TerminateJobObject(self.handle, 1))

    def close(self) -> None:
        if self.handle:
            _check(self.kernel.CloseHandle(self.handle))
            self.handle = None
