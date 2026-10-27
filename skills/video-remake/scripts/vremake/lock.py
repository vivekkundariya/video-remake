"""One writer per project.

Commands that change a project hold an OS file lock on `<project>/.remake.lock` while they
run, so two sessions can't overwrite each other's plan.json, double-spend the budget or pick
the same asset version. The OS releases the lock when the process exits, even on a crash,
so there are no stale locks to clean up. The file is never deleted (that would let two
processes lock different files).
"""

from __future__ import annotations

import json
import os
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .plan import PlanError

LOCK_FILE = ".remake.lock"


class ProjectBusy(PlanError):
    pass


def _try_lock(fd: int) -> bool:
    if sys.platform == "win32":
        import msvcrt
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False
    import fcntl
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


def _holder(path: Path) -> str:
    try:
        info = json.loads(path.read_text() or "{}")
        return f"pid {info['pid']}, `{info['command']}`, since {info['since']}"
    except (OSError, ValueError, KeyError):
        return "another process"


@contextmanager
def project_lock(root: str | Path, command: str):
    root = Path(root)
    if not root.is_dir():
        raise PlanError(f"no project at {root}")
    path = root / LOCK_FILE
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        if not _try_lock(fd):
            raise ProjectBusy(f"project {root} is in use by another remake.py ({_holder(path)}). "
                              "Wait for it to finish, or stop it, then retry.")
        os.ftruncate(fd, 0)
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, json.dumps({"pid": os.getpid(), "command": command,
                                 "since": datetime.now(timezone.utc).isoformat(timespec="seconds")}).encode())
        yield
    finally:
        os.close(fd)   # closing the descriptor releases the lock
