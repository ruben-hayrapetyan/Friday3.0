"""A sample person's database, made beside its place and moved there once it's finished: one stopped partway (Ctrl-C
while three weeks are lived, a failure) isn't there, so the next run makes it again (23 Dec, the audit: the half-made
one was served as ready from then on, with no plan and nothing done). Two runs at once each make their own, and the
first one finished stays (24 Dec, the second audit: they shared one file, and what was left was an empty student)."""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def made_whole(db_path: Path) -> Iterator[Path]:
    """Where to make it: in the same folder, so what else is kept beside a database is where it will be looked for."""
    making = db_path.with_name(f"making-{os.getpid()}-{db_path.name}")
    for left in db_path.parent.glob(f"making-*{db_path.name}*"):  # by runs killed outright
        if left.name.startswith(making.name) or not running(left.name):
            left.unlink(missing_ok=True)
    try:
        yield making
        conn = sqlite3.connect(making)
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")  # the last of it into the file itself, which is all that moves
        conn.close()
        if not db_path.exists():  # else another run's is there, and may be served already
            making.rename(db_path)
    finally:
        for end in ("", "-wal", "-shm"):
            making.with_name(making.name + end).unlink(missing_ok=True)


def running(name: str) -> bool:
    """Whether the process making this file (`making-PID-…`) still runs."""
    pid = name.split("-")[1]
    if not pid.isdecimal():  # made before 24 Dec, by a run that didn't say which
        return False
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:  # another account's: it runs
        return True
    return True
