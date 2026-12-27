"""A drive that is full, or nearly (item held-items). A loop runs for days beside builds and
sessions that fill a drive for a few minutes and free it again, so running out is a thing to wait
out: a status that cannot be written is left unwritten, a record the next start needs is written
once there is room, and no item is begun while there is little."""

from __future__ import annotations

import errno
import re
import shutil
from pathlib import Path
from typing import Callable, Iterable

GB = 1024 ** 3

_ERRNOS = {errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC)}
# ERROR_HANDLE_DISK_FULL and ERROR_DISK_FULL.
_WINDOWS = {39, 112}
_SAID = re.compile(r"no space left on device|not enough space on the disk|ENOSPC|disk quota exceeded", re.IGNORECASE)


def is_full(error: BaseException) -> bool:
    """Whether a write failed because its drive has no room."""
    return isinstance(error, OSError) and (error.errno in _ERRNOS or getattr(error, "winerror", None) in _WINDOWS)


def says_full(text: str | None) -> bool:
    """Whether a program's own words are that a drive has no room."""
    return bool(_SAID.search(text or ""))


def short(folders: Iterable[Path], gb: float) -> list[tuple[str, float]]:
    """The drives of the folders with less than `gb` free - or less than a tenth of the drive, where
    that is less, so that a small volume is not short for its size alone - each by its name with the
    gigabytes it has. A drive that cannot be asked is not short."""
    found, seen = [], set()
    if gb <= 0:
        return found
    for folder in folders:
        folder = Path(folder)
        while not folder.exists() and folder != folder.parent:
            folder = folder.parent
        try:
            drive = folder.stat().st_dev
            use = shutil.disk_usage(folder)
        except OSError:
            continue
        if drive in seen:
            continue
        seen.add(drive)
        if use.free < min(gb * GB, use.total / 10):
            found.append((folder.resolve().drive or str(folder), round(use.free / GB, 1)))
    return found


def tolerant(out: Callable[[str], None]) -> Callable[[str], None]:
    """What prints a line, with one that has no room to be written in left out."""
    def say(line: str) -> None:
        try:
            out(line)
        except OSError as error:
            if not is_full(error):
                raise
    return say


class Log:
    """A file lines are added to, those there is no room for left out: a session is worth more than
    its log."""

    def __init__(self, path: Path):
        self._file = path.open("ab", buffering=0)
        self._broken = False

    def line(self, text: str) -> None:
        data = (b"\n" if self._broken else b"") + (text + "\n").encode("utf-8", errors="replace")
        try:
            while data:
                data = data[self._file.write(data):]
            self._broken = False
        except OSError as error:
            if not is_full(error):
                raise
            # A part of it may be there: the next line begins one of its own.
            self._broken = True

    def __enter__(self) -> Log:
        return self

    def __exit__(self, *_) -> None:
        try:
            self._file.close()
        except OSError as error:
            if not is_full(error):
                raise
