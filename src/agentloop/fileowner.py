"""Whether this process may make a file with another file's owner (item signed-out). Codex saves its
login by writing a new `auth.json` with the old one's security, owner included, and Windows refuses
that when the old one belongs to someone this process may not make owner: Administrators, for one
written by a `codex login` run as administrator. The login then works until it has to be renewed."""

from __future__ import annotations

import ctypes
import os
import tempfile
import uuid
from pathlib import Path

INVALID_OWNER = 1307

_SE_FILE_OBJECT = 1
_OWNER = 1
_WRITE_AND_DELETE = 0x40000000 | 0x00010000
_CREATE_NEW = 1
_TEMPORARY_AND_DELETED_ON_CLOSE = 0x100 | 0x04000000


class _Security(ctypes.Structure):
    _fields_ = [("length", ctypes.c_uint32), ("descriptor", ctypes.c_void_p), ("inherit", ctypes.c_int)]


def refused(path: Path) -> bool:
    """Tried, on an empty file in the temporary folder that is gone again at once: what may own a
    file depends on the process's rights, not only on who runs it. False when it cannot be told."""
    if os.name != "nt" or not path.is_file():
        return False
    advapi = ctypes.WinDLL("advapi32")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    pointer = ctypes.c_void_p
    advapi.GetNamedSecurityInfoW.argtypes = [ctypes.c_wchar_p, ctypes.c_int, ctypes.c_uint32, pointer, pointer, pointer, pointer, pointer]
    advapi.GetNamedSecurityInfoW.restype = ctypes.c_uint32
    kernel.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, pointer, ctypes.c_uint32, ctypes.c_uint32, pointer]
    kernel.CreateFileW.restype = pointer
    kernel.CloseHandle.argtypes = kernel.LocalFree.argtypes = [pointer]
    kernel.LocalFree.restype = pointer
    descriptor = pointer()
    if advapi.GetNamedSecurityInfoW(str(path), _SE_FILE_OBJECT, _OWNER, None, None, None, None, ctypes.byref(descriptor)):
        return False
    try:
        security = _Security(ctypes.sizeof(_Security), descriptor, 0)
        tried = Path(tempfile.gettempdir()) / f"agentloop-owner-{uuid.uuid4()}"
        made = kernel.CreateFileW(str(tried), _WRITE_AND_DELETE, 0, ctypes.byref(security), _CREATE_NEW,
                                  _TEMPORARY_AND_DELETED_ON_CLOSE, None)
        if made in (None, pointer(-1).value):
            return ctypes.get_last_error() == INVALID_OWNER
        kernel.CloseHandle(made)
        return False
    finally:
        kernel.LocalFree(descriptor)
