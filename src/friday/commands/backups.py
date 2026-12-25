"""Friday's backups, and a look at one before you go back to it (24 Dec, the user's answer: "Restore" in Settings →
Integrations). One is made each night (server/jobs.py), one just before each restore (commands/restoring.py), and you
may choose a file you downloaded. Each is a whole copy of the database in one file, in `backups` beside it.

A look says what would go: what you did since. It reads the backup as it is, of any age, and changes nothing: it's
opened as a file that never changes, so not even SQLite's own files are put beside it."""

import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from friday.api.commands import BackupInput
from friday.api.types import Empty
from friday.api.views import BackupLook, BackupOut, BackupsOut
from friday.commands.connecting import data_file
from friday.commands.registry import Ctx, query
from friday.core import among
from friday.core.dates import day_words
from friday.core.db import MIGRATIONS, one, rows
from friday.core.items import FieldError
from friday.core.time import clock_time, device_zone, format_local, parse_utc, to_local
from friday.devices.changes import TRIGGERS
from friday.planner.store import event_links, kv_get

CHOSEN = "chosen.db"  # a file you chose, brought here to look at (server/app.py): one at a time
STAGED = "restoring.db"  # the copy a restore works on (restoring.py)
NIGHTLY, KEPT = "friday-*.db", "before-*.db"
RESTORED = "restored"  # kv: when you went back ("at"), to when ("to"), the backup of before, the last change then
YOU = ("you", "cli", "phone")  # who a change is yours by, with an assistant you let make one

NOT_ONE = "That file isn't a backup of Friday's"
DAMAGED = "That backup is damaged, so Friday can't go back to it. Try one from another night"
NEWER = "That backup is from a newer Friday than this one. Update Friday, then go back to it"
GONE = "That backup isn't there any more"


def folder_of(conn: sqlite3.Connection) -> Path:
    return data_file(conn).parent / "backups"


def make(conn: sqlite3.Connection, target: Path) -> Path:
    """The database as it is, whole in one file. It has its name only once it's whole: a full disk left an empty file
    by that name, which read as the day's backup (24 Dec, the second audit)."""
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(f"{target.name}.part")
    part.unlink(missing_ok=True)
    try:
        with closing(sqlite3.connect(part)) as copy:
            conn.backup(copy)
            copy.execute("PRAGMA secure_delete = ON")
            copy.execute("DELETE FROM among WHERE name = ?", [among.SECRET])  # who has the file can't read on from it
            copy.commit()
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)
    return target


def clear_unfinished(folder: Path) -> None:
    """What a Friday that quit in the middle of a backup or a restore left there, and a file you chose and didn't go
    back to."""
    empty = [f for f in folder.glob("*.db") if not f.stat().st_size]
    for left in [*folder.glob("*.db.part*"), *folder.glob(f"{STAGED}*"), *folder.glob(f"{CHOSEN}*"), *empty]:
        left.unlink(missing_ok=True)


def backup(conn: sqlite3.Connection, folder: Path, keep: int, today: date, again: bool = True) -> Path:
    """The day's backup, keeping the newest `keep`. Unless `again`, the day's own stays if there's one (`went_back`)."""
    folder.mkdir(parents=True, exist_ok=True)
    clear_unfinished(folder)
    target = folder / f"friday-{today.isoformat()}.db"
    if again or not target.exists():
        make(conn, target)
    for old in sorted(folder.glob(NIGHTLY))[: -max(1, keep)]:  # today's always: `[:-0]` removed none
        old.unlink()
    # Those from before a restore go by their age, never by how many: after a few nights tried in a row, the first
    # is the only one with your real today in it.
    oldest = min((f.name.removeprefix("friday-") for f in folder.glob(NIGHTLY)), default="")
    for old in folder.glob(KEPT):
        if old.name.removeprefix("before-")[:10] < oldest[:10]:
            old.unlink()
    return target


def went_back(conn: sqlite3.Connection, today: date, tz: str, user_id: int) -> bool:
    """Whether you went back to a backup today: the day's own is then from before, and the only one of that night, so
    the pass that catches up after a restore leaves it (24 Dec)."""
    went = kv_get(conn, RESTORED, None, user_id)
    return bool(went) and to_local(parse_utc(went["at"]), tz).date() >= today


def opened(path: Path) -> sqlite3.Connection:
    """The backup, to read only. `immutable`: no files of SQLite's beside it, and no waiting for anyone."""
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro&immutable=1", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def checked(path: Path) -> None:
    """Refuses, in words, a file that isn't Friday's, isn't whole, or is a newer Friday's."""
    if not path.is_file():
        raise FieldError("file", GONE)
    try:
        with closing(opened(path)) as conn:
            made = {(r["type"], r["name"]) for r in conn.execute("SELECT type, name FROM sqlite_master")}
            triggers = {tuple(r) for r in conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'trigger'")}
            if not {("table", t) for t in ("items", "command_log", "settings", "kv")} <= made:
                raise FieldError("file", NOT_ONE)
            # Any but Friday's own (your devices' changes, noted): they would run in a migration
            if any(kind == "view" for kind, _ in made) or triggers - {(n, t.sql) for n, t in TRIGGERS.items()}:
                raise FieldError("file", NOT_ONE)
            if [r[0] for r in conn.execute("PRAGMA integrity_check(1)")] != ["ok"]:
                raise FieldError("file", DAMAGED)
            files = {p.name for p in MIGRATIONS.glob("*.sql")}
            ran = set()
            if ("table", "schema_migrations") in made:  # else from before their names were kept: their number says
                ran = {r[0] for r in conn.execute("SELECT name FROM schema_migrations")}
            last = max(int(name.split("_")[0]) for name in files)
            if ran - files or conn.execute("PRAGMA user_version").fetchone()[0] > last:
                raise FieldError("file", NEWER)
    except sqlite3.DatabaseError as error:
        words = NOT_ONE if "not a database" in str(error) else DAMAGED
        raise FieldError("file", words) from error


def as_of(conn: sqlite3.Connection) -> int | None:
    """When a backup was made, by what's in it, to the minute (Friday's jobs go round each minute): the file's own
    time is when it was copied or downloaded."""
    said = []
    for column, table in (("at_utc", "command_log"), ("created_utc", "plans"), ("last_run_utc", "job_runs")):
        found = one(conn, f"SELECT max({column}) AS at FROM {table}")
        said += [found["at"]] if found and found["at"] else []
    return parse_utc(max(said)) if said else None


def zone_of(ctx: Ctx) -> str:
    """Friday's zone, or this computer's before Friday has one: a new Friday may go back to an old one's backup."""
    return ctx.settings["time"].timezone or device_zone() or "UTC"


def day_of(ctx: Ctx, moment: str) -> date:
    return to_local(parse_utc(moment), zone_of(ctx)).date()


def named(ctx: Ctx, at: int | None) -> str:
    """ "last night, 3:30am", "today, 2:14pm", "Wed, Dec 23, 3:30am"."""
    if at is None:
        return "a new Friday"
    when, now = to_local(at, zone_of(ctx)), to_local(ctx.now_utc, zone_of(ctx))
    day = f"{day_words(when)}{'' if when.year == now.year else f', {when.year}'}"
    if when.date() == now.date():
        day = "last night" if when.hour * 60 + when.minute < ctx.day_start else "today"
    return f"{day}, {clock_time(when)}"


def out(ctx: Ctx, path: Path) -> BackupOut:
    at = None
    try:
        with closing(opened(path)) as conn:
            at = as_of(conn)
    except sqlite3.DatabaseError:  # listed all the same: choosing it says what's wrong with it
        at = int(path.stat().st_mtime // 60)
    return BackupOut(
        file=path.name,
        name=named(ctx, at),
        at=format_local(to_local(at, zone_of(ctx))) if at is not None else None,
        before=path.match(KEPT),
    )


@query("backups")
def backups(ctx: Ctx, inp: Empty) -> BackupsOut:
    """The backups Friday keeps, newest first: one from each night, and one from just before each time you went back."""
    folder = folder_of(ctx.conn)
    found = [out(ctx, f) for f in [*folder.glob(NIGHTLY), *folder.glob(KEPT)]]
    went = kv_get(ctx.conn, RESTORED, None, ctx.user_id)
    if went and (day_of(ctx, went["at"]) != day_of(ctx, ctx.now_text) or not (folder / went["before"]).is_file()):
        went = None  # "Come back to today" is for the day you went back on; after it, the list has it
    return BackupsOut(
        backups=sorted(found, key=lambda b: b.at or "", reverse=True),
        restored=named(ctx, parse_utc(went["to"]) if went["to"] else None) if went else None,
        come_back=went["before"] if went else None,
    )


def path_of(ctx: Ctx, file: str) -> Path:
    """The backup by that name: one that's listed, or the file you chose. A path from outside the folder is neither."""
    folder = folder_of(ctx.conn)
    for path in [*folder.glob(NIGHTLY), *folder.glob(KEPT), folder / CHOSEN]:
        if path.name == file and path.is_file():
            return path
    raise FieldError("file", GONE)


@query("backup_look")
def backup_look(ctx: Ctx, inp: BackupInput) -> BackupLook:
    """What going back to a backup would undo: what you did since it was made. Nothing changes yet."""
    path = path_of(ctx, inp.file)
    checked(path)
    with closing(opened(path)) as conn:
        at, since = as_of(conn), done_since(ctx, conn)
    return BackupLook(file=path.name, name=named(ctx, at), said=since.said(), nothing=not since)


@dataclass
class Since:
    todos: int = 0
    events: int = 0
    ticked: int = 0
    other: int = 0

    def __bool__(self) -> bool:
        return bool(self.todos or self.events or self.ticked or self.other)

    def said(self) -> str:
        if not self:
            return "You did nothing since then, so nothing of yours goes."
        parts = [
            f"{self.todos} to-do{'s' if self.todos != 1 else ''} added" if self.todos else "",
            f"{self.events} event{'s' if self.events != 1 else ''} added only in Friday" if self.events else "",
            f"{self.ticked} ticked off" if self.ticked else "",
            f"{self.other} other change{'s' if self.other != 1 else ''}" if self.other else "",
        ]
        return f"What you did since then goes: {', '.join(p for p in parts if p)}."


def done_since(ctx: Ctx, backup: sqlite3.Connection) -> Since:
    """What you did that the backup hasn't, as it still stands: from the log of changes, so it's what you did and not
    what your calendars and to-do apps brought, which they bring again."""
    had = {(r["id"], r["at_utc"], r["command"]) for r in rows(backup, "SELECT id, at_utc, command FROM command_log")}
    had_ids = {id_ for id_, _, _ in had}
    status = {
        r["id"]: r["status"] for r in rows(ctx.conn, "SELECT id, status FROM items WHERE user_id = ?", [ctx.user_id])
    }
    on_a_calendar = event_links(ctx.conn, ctx.user_id)
    since = Since()
    todos, events, ticked = set[int](), set[int](), set[int]()
    for r in rows(
        ctx.conn,
        "SELECT * FROM command_log WHERE user_id = ? AND undone_by IS NULL ORDER BY id",
        [ctx.user_id],
    ):
        if (r["id"], r["at_utc"], r["command"]) in had or not (r["actor"] in YOU or r["actor"].startswith("mcp:")):
            continue
        if r["command"] == "undo" and json.loads(r["input"])["command_id"] not in had_ids:
            continue  # it and what it undid are both since: nothing of either is left
        added, made, off = counted(json.loads(r["undo"] or "[]"))
        added = {i for i in added if status.get(i) in ("todo", "done")}
        made = {i for i in made if status.get(i) in ("todo", "done")}
        off = {i for i in off if status.get(i) == "done"}
        todos, ticked, events = todos | added, ticked | off, events | {i for i in made if i not in on_a_calendar}
        since.other += r["undo"] is not None and not added and not made and not off
    since.todos, since.events, since.ticked = len(todos), len(events), len(ticked)
    return since


def counted(changes: list[dict[str, Any]]) -> tuple[set[int], set[int], set[int]]:
    """The to-dos and the events a change added, and what it ticked off. A project's steps, and a repeat's times,
    added with it, are part of the one thing you added."""
    new = {c["key"]["id"]: c["after"] for c in changes if c["op"] == "insert" and c["table"] == "items"}
    first: dict[int, int] = {}  # a repeat's first time stands for it
    for i, item in sorted(new.items()):
        if item["series_id"] is not None:
            first.setdefault(item["series_id"], i)
    whole = {
        i: item for i, item in new.items() if item["parent_id"] not in new and first.get(item["series_id"] or 0, i) == i
    }
    todos = {i for i, item in whole.items() if item["when_kind"] != "fixed"}
    off = {
        c["key"]["id"]
        for c in changes
        if c["op"] == "update" and c["table"] == "items"
        and c["after"]["status"] == "done" != c["before"]["status"]
    }  # fmt: skip
    return todos, set(whole) - todos, off
