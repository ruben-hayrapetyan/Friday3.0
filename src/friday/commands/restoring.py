"""Going back to a backup (24 Dec, the user's answer: "Restore" in Settings → Integrations). The most dangerous thing
Friday does, so:

- A copy of the backup is worked on, never the backup. It's checked, and brought up to this version as a start does.
- Then all of it is one write of SQLite's on the live database: what's there is backed up and that backup checked, the
  rows go, the backup's come, and what must stay as it is now is put back. Cut off at any moment (a crash, a full
  disk), SQLite leaves the database as it was before; no file is swapped under a running server.
- Nothing else of Friday's runs meanwhile (`alone`, server/gate.py): no plan, job or change of yours reads half of
  each or writes what belonged to the other.

What stays as it is now is what's true of this computer and of the world rather than of your plans: who may open
Friday, which AI you use and where it sends things, the terms you accepted, what your calendars have. A change that
went to a calendar since isn't sent again; your calendars, to-do apps and mail are read again from where the backup had
got to, so what they have now comes in, once. And no number is given twice: another window, the phone or a calendar may
still hold the number of a to-do that went."""

import logging
import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from friday.api.commands import BackupInput, Restored
from friday.commands.as_now import Now
from friday.commands.backups import (
    DAMAGED,
    KEPT,
    RESTORED,
    STAGED,
    as_of,
    checked,
    day_of,
    folder_of,
    make,
    named,
    opened,
    path_of,
    zone_of,
)
from friday.commands.connecting import data_file
from friday.commands.registry import Ctx, command
from friday.core.db import begin_write, connect, rows
from friday.core.items import FieldError
from friday.core.time import format_utc, to_local
from friday.planner.store import kv_set

log = logging.getLogger("friday.restoring")

# Tables left as they are: what your devices were told, which migrations ran (the same ones, by then), and what your
# devices keep in step by: going back is a change like any other to them (devices/changes.py)
STAY = ("schema_migrations", "notifications", "push_subscriptions", "sqlite_sequence", "among", "numbered",
        "in_step", "touched")  # fmt: skip


@command("backup_restore", logged=False, alone=True)
def backup_restore(ctx: Ctx, inp: BackupInput) -> Restored:
    """Go back to a backup: Friday is as it was then. How things are now is backed up first, so you can come back."""
    path = path_of(ctx, inp.file)
    staged = folder_of(ctx.conn) / STAGED
    try:
        clear(staged)
        shutil.copyfile(path, staged)
        checked(staged)
        with closing(opened(staged)) as backup:
            at = as_of(backup)
        try:
            connect(staged).close()  # an older Friday's is brought up to this one, as at a start
        except sqlite3.Error as error:
            log.exception("bringing %s up to this version", path.name)
            raise FieldError("file", DAMAGED) from error
        come_back = swap(ctx, staged, at, coming_back=path.match(KEPT))
    except (sqlite3.Error, OSError) as error:
        log.exception("going back to %s", path.name)
        why = "the disk is full" if "full" in str(error) or "space" in str(error) else type(error).__name__
        raise FieldError("file", f"Friday couldn't go back to that backup ({why}). Nothing has changed") from error
    finally:
        clear(staged)
    log.info("went back to %s; as it was before is in %s", path.name, come_back)
    name = named(ctx, at)
    return Restored(message=f"Friday is as it was {name}.", name=name, come_back=come_back)


def clear(staged: Path) -> None:
    for left in staged.parent.glob(f"{staged.name}*"):
        left.unlink(missing_ok=True)


@contextmanager
def attached(conn: sqlite3.Connection, staged: Path) -> Iterator[None]:
    """The backup's copy beside the live database, as `old`, the two in one write. Rows point at each other across
    tables, so the foreign keys are off while they're swapped, and looked at after."""
    assert not conn.in_transaction
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("ATTACH ? AS old", [str(staged)])
    try:
        begin_write(conn, "going back to a backup")
        try:
            yield
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:  # a full disk may have ended it already
                conn.execute("ROLLBACK")
            raise
    finally:
        conn.execute("DETACH old")
        conn.execute("PRAGMA foreign_keys = ON")


def swap(ctx: Ctx, staged: Path, at: int | None, coming_back: bool) -> str | None:
    """The backup's rows for the live ones. Returns the backup that "Come back to today" goes back to."""
    conn = ctx.conn
    with attached(conn, staged):
        before = kept_first(ctx)
        now = Now(conn, ctx.user_id)
        for table in tables(conn):
            if table in STAY:
                continue
            columns = ", ".join(r["name"] for r in rows(conn, f"PRAGMA main.table_info({table})"))
            conn.execute(f"DELETE FROM main.{table}")
            conn.execute(f"INSERT INTO main.{table} ({columns}) SELECT {columns} FROM old.{table}")
        now.put_back(ctx.now_text)
        come_back = None if coming_back else today(ctx, now, before.name)
        conn.execute("DELETE FROM main.kv WHERE user_id = ? AND key = ?", [ctx.user_id, RESTORED])
        if come_back is not None:
            log_id = conn.execute("SELECT max(id) FROM main.command_log").fetchone()[0]
            to = format_utc(at) if at is not None else None
            kv_set(conn, RESTORED, {"at": ctx.now_text, "to": to, "before": come_back, "log": log_id}, ctx.user_id)
        broken, was = (len(conn.execute(f"PRAGMA {db}.foreign_key_check").fetchall()) for db in ("main", "old"))
        if broken > was:
            raise FieldError("file", DAMAGED)
    return come_back


def today(ctx: Ctx, now: Now, before: str) -> str:
    """The backup of today as it was. One night tried after another, with nothing done in between: still the one from
    before the first."""
    went = now.went
    if went is None or went["since"] or day_of(ctx, went["at"]) != day_of(ctx, ctx.now_text):
        return before
    return went["before"] if (folder_of(ctx.conn) / went["before"]).is_file() else before


def kept_first(ctx: Ctx) -> Path:
    """The database as it is now, in a backup of its own, checked before anything goes. Read by a connection of its own
    while this one holds every other write off, so it's all there is."""
    name = f"before-{to_local(ctx.now_utc, zone_of(ctx)):%Y-%m-%dT%H%M}"
    folder, n = folder_of(ctx.conn), 1
    while (target := folder / f"{name}{'' if n == 1 else f'-{n}'}.db").exists():
        n += 1
    with closing(sqlite3.connect(data_file(ctx.conn))) as live:
        make(live, target)
    try:
        checked(target)
    except FieldError as error:
        target.unlink(missing_ok=True)
        raise FieldError("file", "Friday couldn't back up how things are now, so nothing has changed") from error
    return target


def tables(conn: sqlite3.Connection) -> list[str]:
    """Friday's tables, all of which the backup has: it's been brought up to this version."""
    here, there = (
        {r["name"] for r in rows(conn, f"SELECT name FROM {db}.sqlite_master WHERE type = 'table'")}
        for db in ("main", "old")
    )
    if here - there:
        raise FieldError("file", DAMAGED)
    return sorted(here)
