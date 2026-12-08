"""Exclusive local dashboard process lock on Linux/POSIX.

Does not lock independent CLI tools or provide a network security boundary.
"""
import os
import stat
from contextlib import contextmanager
from pathlib import Path

@contextmanager
def dashboard_lock(root):
    import fcntl
    root=Path(root).resolve()
    root.mkdir(parents=True,exist_ok=True)
    path=root/".genesis-dashboard.lock"
    fd=os.open(path,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_nlink!=1:
            raise ValueError("invalid dashboard lock file")
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc:raise ValueError("another dashboard process holds this workspace lock") from exc
        yield root
    finally:os.close(fd)
