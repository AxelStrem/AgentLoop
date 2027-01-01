"""What a session starts, held together on Windows by a job object (item left-over-processes).

A process is known there by its parent alone, and once claude has exited, the shells and programs
it started have no living parent to be found from: headless Godot runs went on for hours after
their session. Everything a process in a job starts is in the job too, whoever its parent is, and
the OS ends the whole job once its last handle is closed. So the loop ends a session's job when it
is done with the session, and the OS ends it when the loop itself crashes or is ended by force.

A job is kept by the session's scratch folder, which a triage and its build share: what the first
started is still there for the second. On macOS and Linux nothing here is needed: runner.end_left
finds such processes by the AGENT_SCRATCH in their environment.

Breaking away is not allowed (JOB_OBJECT_LIMIT_BREAKAWAY_OK), since a program that does so whenever
it may would escape. A loop started by hand from inside a session therefore ends with it.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import threading
import time
from pathlib import Path, PureWindowsPath
from typing import Any

# How long the processes of a job that was ended are waited for.
ENDING = 5.0

CREATE_SUSPENDED = 0x4
_KILL_ON_JOB_CLOSE = 0x2000
# JOBOBJECTINFOCLASS
_ACCOUNTING, _PROCESS_IDS, _EXTENDED_LIMITS = 1, 3, 9
_MORE_DATA = 234
_INVALID_HANDLE = ctypes.c_void_p(-1).value

# The open jobs of this process, each by its session's scratch folder.
_jobs: dict[PureWindowsPath, int] = {}
_lock = threading.Lock()


# Windows' DWORD is 32 bits everywhere; wintypes' is a C long, which is not.
_DWORD = ctypes.c_uint32


class _Limits(ctypes.Structure):
    # JOBOBJECT_EXTENDED_LIMIT_INFORMATION, its two inner structures written out.
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64), ("LimitFlags", _DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t), ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", _DWORD), ("Affinity", ctypes.c_size_t), ("PriorityClass", _DWORD),
                ("SchedulingClass", _DWORD), ("IoInfo", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t)]


class _Accounting(ctypes.Structure):
    # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION
    _fields_ = [("Times", ctypes.c_int64 * 4), ("TotalPageFaultCount", _DWORD), ("TotalProcesses", _DWORD),
                ("ActiveProcesses", _DWORD), ("TotalTerminatedProcesses", _DWORD)]


class _Thread(ctypes.Structure):
    # THREADENTRY32
    _fields_ = [("dwSize", _DWORD), ("cntUsage", _DWORD), ("th32ThreadID", _DWORD), ("th32OwnerProcessID", _DWORD),
                ("tpBasePri", ctypes.c_int32), ("tpDeltaPri", ctypes.c_int32), ("dwFlags", _DWORD)]


def start(argv: list[str], scratch: str | os.PathLike | None, **options: Any) -> subprocess.Popen:
    """Starts a session's program, as Popen does; on Windows in the job of its scratch folder. A
    job that cannot be had is no reason not to run the session: it then runs without one."""
    if os.name != "nt" or not scratch:
        return subprocess.Popen(argv, **options)
    try:
        job = _job_of(scratch)
    except OSError:
        return subprocess.Popen(argv, **options)
    # Suspended until it is in the job: claude.cmd is a cmd.exe that starts node at once, and a
    # child begun before then would be outside it.
    options["creationflags"] = options.get("creationflags", 0) | CREATE_SUSPENDED
    process = subprocess.Popen(argv, **options)
    try:
        # Refused, it runs without the job.
        _kernel().AssignProcessToJobObject(job, int(process._handle))
        _resume(process.pid)
    except BaseException:
        # Never left suspended, holding its pipes, with nobody to end it.
        process.kill()
        process.wait()
        for pipe in (process.stdin, process.stdout, process.stderr):
            if pipe:
                pipe.close()
        raise
    return process


def end(*folders: Path) -> list[tuple[str, int]]:
    """Ends everything in the jobs whose scratch folder is one of these or inside it: the name and
    pid of each process ended."""
    with _lock:
        jobs = [_jobs.pop(scratch) for scratch in list(_jobs) if within(scratch, folders)]
    ended = []
    for job in jobs:
        try:
            ended += [(_name(pid), pid) for pid in _pids(job)]
            _kernel().TerminateJobObject(job, 1)
            deadline = time.monotonic() + ENDING
            while _active(job) and time.monotonic() < deadline:
                time.sleep(0.02)
        finally:
            # Which ends whatever is still in it.
            _kernel().CloseHandle(job)
    return sorted(ended, key=lambda each: each[1])


def within(scratch: PureWindowsPath, folders: tuple[Path, ...]) -> bool:
    """By whole parts, whatever the case and slashes, as Windows compares paths."""
    return any(scratch.is_relative_to(PureWindowsPath(folder)) for folder in folders)


def _job_of(scratch: str | os.PathLike) -> int:
    key = PureWindowsPath(scratch)
    with _lock:
        if key not in _jobs:
            _jobs[key] = _create()
        return _jobs[key]


def _create() -> int:
    kernel = _kernel()
    # With no security attributes the handle is not inherited: a child holding one would keep the
    # job alive after the loop.
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    limits = _Limits(LimitFlags=_KILL_ON_JOB_CLOSE)
    if not kernel.SetInformationJobObject(job, _EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)):
        error = ctypes.WinError(ctypes.get_last_error())
        kernel.CloseHandle(job)
        raise error
    return job


def _resume(pid: int) -> None:
    """Lets a process started suspended run. Popen closes the handle of its thread, so the thread -
    the only one it has yet - is looked up."""
    kernel = _kernel()
    snapshot = kernel.CreateToolhelp32Snapshot(0x4, 0)  # TH32CS_SNAPTHREAD
    if not snapshot or snapshot == _INVALID_HANDLE:
        raise ctypes.WinError(ctypes.get_last_error())
    resumed = False
    try:
        entry = _Thread(dwSize=ctypes.sizeof(_Thread))
        more = kernel.Thread32First(snapshot, ctypes.byref(entry))
        while more:
            if entry.th32OwnerProcessID == pid:
                thread = kernel.OpenThread(0x2, False, entry.th32ThreadID)  # THREAD_SUSPEND_RESUME
                if thread:
                    resumed = kernel.ResumeThread(thread) != 0xFFFFFFFF or resumed
                    kernel.CloseHandle(thread)
            more = kernel.Thread32Next(snapshot, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)
    if not resumed:
        raise OSError("a session's program could not be resumed after it was put in its job")


def _pids(job: int) -> list[int]:
    room = 256
    while True:
        class Listed(ctypes.Structure):
            # JOBOBJECT_BASIC_PROCESS_ID_LIST
            _fields_ = [("assigned", _DWORD), ("count", _DWORD), ("pids", ctypes.c_size_t * room)]

        listed = Listed()
        if _kernel().QueryInformationJobObject(job, _PROCESS_IDS, ctypes.byref(listed), ctypes.sizeof(listed), None):
            return list(listed.pids[:listed.count])
        if ctypes.get_last_error() != _MORE_DATA or room > 100_000:
            return []
        room *= 4


def _active(job: int) -> int:
    said = _Accounting()
    if not _kernel().QueryInformationJobObject(job, _ACCOUNTING, ctypes.byref(said), ctypes.sizeof(said), None):
        return 0
    return said.ActiveProcesses


def _name(pid: int) -> str:
    kernel = _kernel()
    handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return "a process"
    try:
        size = _DWORD(32768)
        path = ctypes.create_unicode_buffer(size.value)
        if not kernel.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
            return "a process"
        return PureWindowsPath(path.value).name
    finally:
        kernel.CloseHandle(handle)


_loaded: Any = None


def _kernel() -> Any:
    """kernel32, told what each call used here takes: a handle is as wide as a pointer, and ctypes
    would cut it to an int."""
    global _loaded
    if _loaded is None:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        handle, flag, pointer = ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p
        for name, gives, takes in (
            ("CreateJobObjectW", handle, (pointer, ctypes.c_wchar_p)),
            ("SetInformationJobObject", flag, (handle, ctypes.c_int, pointer, _DWORD)),
            ("QueryInformationJobObject", flag, (handle, ctypes.c_int, pointer, _DWORD, pointer)),
            ("AssignProcessToJobObject", flag, (handle, handle)),
            ("TerminateJobObject", flag, (handle, ctypes.c_uint)),
            ("CreateToolhelp32Snapshot", handle, (_DWORD, _DWORD)),
            ("Thread32First", flag, (handle, pointer)),
            ("Thread32Next", flag, (handle, pointer)),
            ("OpenThread", handle, (_DWORD, flag, _DWORD)),
            ("ResumeThread", _DWORD, (handle,)),
            ("OpenProcess", handle, (_DWORD, flag, _DWORD)),
            ("QueryFullProcessImageNameW", flag, (handle, _DWORD, pointer, pointer)),
            ("CloseHandle", flag, (handle,)),
        ):
            call = getattr(kernel, name)
            call.restype, call.argtypes = gives, takes
        _loaded = kernel
    return _loaded
