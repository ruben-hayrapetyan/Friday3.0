"""A sample person's database, made beside its place and moved there once it's finished: one stopped partway (Ctrl-C
while three weeks are lived, a failure) isn't there, so the next run makes it again (23 Dec, the audit: the half-made
one was served as ready from then on, with no plan and nothing done)."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def made_whole(db_path: Path) -> Iterator[Path]:
    """Where to make it: in the same folder, so what else is kept beside a database is where it will be looked for."""
    making = db_path.with_name(f"making-{db_path.name}")
    clear(making)  # one killed outright
    try:
        yield making
        conn = sqlite3.connect(making)
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")  # the last of it into the file itself, which is all that moves
        conn.close()
        making.rename(db_path)
    finally:
        clear(making)


def clear(making: Path) -> None:
    for end in ("", "-wal", "-shm"):
        making.with_name(making.name + end).unlink(missing_ok=True)
