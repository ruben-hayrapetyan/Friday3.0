"""Every database write a command makes, recorded so the command can be undone (DESIGN §9.2).

Undo data is the list of changes: an insert is undone by deleting the row, an update by restoring the row before,
a delete by inserting the full row again. Undo applies only if every row still looks as the command left it.
"""

import json
import sqlite3
from collections.abc import Iterator, Set
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cached_property
from typing import Any

from friday.core.db import joined, one
from friday.core.numbers import number_for, replaced

# What Friday's own jobs keep in a row beside what a command wrote there: when a calendar was last read and how that
# went, how sending a change to it goes, the rule a calendar gives its repeat, what it says of an event. When a job
# changed them since, that's no change of yours: no reason to refuse an undo, which leaves them as they are.
JOBS_OWN = {
    "sources": ("last_sync_utc", "last_error", "failures"),
    "event_writes": ("done_utc", "tries", "error", "calendar_id", "rule", "taken_utc"),
    "source_writes": ("done_utc", "tries", "error"),
    "series": ("rrule", "updated_utc"),  # a calendar's own repeat only (series.keep_calendar_rules)
    "suggestions": ("input",),  # lastread.now_has
}

# In the settings of a to-do service, what only its reads write: whether it was ever read, what went wrong, what they
# learned of its lists (24 Dec, the audit: how its to-dos arrive couldn't be undone once it had been read).
READS_OWN = ("synced", "problem", "unsure", "teams")

# Tables without an `id` column, keyed by these columns instead.
TABLE_KEYS = {
    "blocks": ("plan_id", "item_id", "start_utc"),
    "timer": ("user_id", "item_id"),
    "reviews": ("user_id", "date"),
    "day_overrides": ("user_id", "date"),
    "settings": ("user_id", "key"),
    "kv": ("user_id", "key"),
    "checkins": ("user_id", "date"),
    "learned_profile": ("user_id", "version"),
}

Key = dict[str, Any]
Row = dict[str, Any]


class CantUndo(ValueError):
    """Why a change can't be undone, in the words you read."""


class PartOfIt(CantUndo):
    """Undoing the adding of a project that steps were added to since: they're in it."""

    def __init__(self, title: str):
        super().__init__(f"you've added to {title} since: undo that first, or delete {title} instead")


class TimesSince(CantUndo):
    """Undoing the adding of a repeat, with one of the times Friday made since then changed or done by you."""

    def __init__(self, title: str):
        super().__init__(f"you've changed a time of {title} that came since: end it or delete it instead")


class WorkSince(CantUndo):
    def __init__(self) -> None:
        super().__init__("you've worked on it since (that time would go too): drop it instead, or mark it done")


@dataclass(frozen=True)
class Later:
    """A command logged after the one being undone that changed the same row."""

    id: int
    command: str
    actor: str


class StaleUndo(CantUndo):
    """A row changed since, `by` a later command when one did. `row`: as it is now, or as the change left it when it's
    gone; `commands/undo.py` says it in words (23 Dec, the audit: "items {'id': 4} changed since; undo C11 (edit)
    first" was shown as it was)."""

    def __init__(self, table: str, row: Row, by: Later | None):
        super().__init__(f"{table} {row} changed since")
        self.table, self.row, self.by = table, row, by


def key_columns(table: str) -> tuple[str, ...]:
    return TABLE_KEYS.get(table, ("id",))


def where(key: Key) -> tuple[str, list[Any]]:
    return " AND ".join(f"{column} = ?" for column in key), list(key.values())


class Writer:
    def __init__(self, conn: sqlite3.Connection, user_id: int):
        self.conn = conn
        self.user_id = user_id
        self.changes: list[dict[str, Any]] = []
        self.read: int | None = None  # the number of what's made next, a to-do or a repeat (core/numbers.as_read)

    def fetch(self, table: str, key: Key) -> Row | None:
        clause, params = where(key)
        return one(self.conn, f"SELECT * FROM {table} WHERE {clause}", params)

    def insert(self, table: str, values: Row) -> int:
        values = {"user_id": self.user_id} | values
        read = None
        if table in ("items", "series"):
            read, self.read = self.read, None
        if (number := number_for(self.conn, table, values, read)) is not None:
            values = values | {"id": number}
        columns = ", ".join(values)
        cursor = self.conn.execute(
            f"INSERT INTO {table} ({columns}) VALUES ({', '.join('?' * len(values))})", list(values.values())
        )
        key = {c: values[c] for c in key_columns(table)} if table in TABLE_KEYS else {"id": cursor.lastrowid}
        self.changes.append({"op": "insert", "table": table, "key": key, "after": self.fetch(table, key)})
        return int(cursor.lastrowid or 0)

    def update(self, table: str, key: Key, values: Row) -> None:
        before = self.fetch(table, key)
        if before is None:
            raise ValueError(f"{table} {key} doesn't exist")
        if all(before.get(k) == v for k, v in values.items()):
            return
        clause, params = where(key)
        assignments = ", ".join(f"{column} = ?" for column in values)
        self.conn.execute(f"UPDATE {table} SET {assignments} WHERE {clause}", [*values.values(), *params])
        after = self.fetch(table, key)
        self.changes.append({"op": "update", "table": table, "key": key, "before": before, "after": after})

    def delete(self, table: str, key: Key) -> None:
        before = self.fetch(table, key)
        if before is None:
            return
        clause, params = where(key)
        self.conn.execute(f"DELETE FROM {table} WHERE {clause}", params)
        if table == "event_writes":
            replaced(self.conn, before)
        self.changes.append({"op": "delete", "table": table, "key": key, "before": before})

    def upsert(self, table: str, key: Key, values: Row) -> None:
        # Held from the look to the write: a command that isn't logged has no transaction of its own, and a sync that
        # made the row in between made this one an error (25 Dec)
        with joined(self.conn):
            if self.fetch(table, key) is None:
                self.insert(table, key | values)
            else:
                self.update(table, key, values)

    @contextmanager
    def written(self, table: str, key: Key) -> Iterator[None]:
        """A row another part of Friday writes (devices/changes.py), kept as any change here is: Undo puts it back."""
        before = self.fetch(table, key)
        yield
        after = self.fetch(table, key)
        if before == after:
            return
        op = "insert" if before is None else "delete" if after is None else "update"
        rows = {"before": before, "after": after}
        change = {"op": op, "table": table, "key": key}
        self.changes.append(change | {side: row for side, row in rows.items() if row is not None})

    @contextmanager
    def together(self) -> Iterator[None]:
        """The writes made inside, all of them or, if one is refused, none; for a command that goes on without it."""
        kept = len(self.changes)
        self.conn.execute("SAVEPOINT together")
        try:
            yield
        except BaseException:
            self.conn.execute("ROLLBACK TO together")
            del self.changes[kept:]
            raise
        finally:
            self.conn.execute("RELEASE together")

    def undo_data(self) -> str | None:
        return json.dumps(self.changes) if self.changes else None

    def revert(
        self, changes: list[dict[str, Any]], later_writer: "LaterCommands", on_calendar: Set[int] = frozenset()
    ) -> None:
        """Undo `changes`, newest first, through this writer so the undo can itself be undone. An item they made that a
        calendar has too (`on_calendar`) is kept as dropped, as Delete keeps it, so the calendar's copy stays tied to
        it until it's gone there; its repeat, made with it, still goes."""
        changes = self.as_now(one_each(changes))
        changes += self.times_since(changes)
        kept = self.categories_kept(changes)
        changes = [c for c in changes if not (c["table"] == "areas" and c["key"].get("id") in kept)]
        made_and_there = {c["key"]["id"] for c in changes if made_item(c)} & on_calendar
        going = {(c["table"], c["key"].get("id")) for c in changes if c["op"] == "insert"}
        going -= {("items", i) for i in made_and_there}
        changes = [dropped(c, going) if made_item(c) and c["key"]["id"] in made_and_there else c for c in changes]
        final = last_of(changes)  # a command may write one row twice; its last write is what to find
        changes = [c for c in changes if not passing(c)]  # a replan may have taken them since: nothing to put back
        for change in final.values():
            if not passing(change):
                self.check_unchanged(change, later_writer)
        # Taking back an item's adding would take the work timed on it since with it, which the database removes
        # along with the item and no undo gives back (audit, 8 Nov).
        made = {c["key"].get("id") for c in changes if c["op"] == "insert" and c["table"] == "items"}
        mine = {json.dumps(c["key"], sort_keys=True) for c in changes if c["table"] in ("progress", "timer")}
        for item_id in made:
            self.check_nothing_in(item_id, changes)
        for table in ("progress", "timer"):
            for item_id in made:
                for row in self.conn.execute(f"SELECT * FROM {table} WHERE item_id = ?", [item_id]).fetchall():
                    key = {k: row[k] for k in key_columns(table)}
                    if json.dumps(key, sort_keys=True) not in mine:
                        raise WorkSince
        for change in reversed(changes):
            table, key = change["table"], change["key"]
            if change["op"] == "insert":
                if table == "items":  # recorded too: the database takes them along with the item unasked
                    for row in self.conn.execute(
                        "SELECT id FROM event_writes WHERE item_id = ?", [key["id"]]
                    ).fetchall():
                        self.delete("event_writes", {"id": row["id"]})
                self.delete(table, key)
            elif change["op"] == "update":
                self.update(table, key, {k: v for k, v in change["before"].items() if k not in key})
            else:
                self.insert(table, {k: v for k, v in change["before"].items() if k != "user_id"})

    def times_since(self, changes: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The times of a repeat these changes made that Friday has added since, each night: they go with it (23 Dec:
        undoing the add of a repeat a day later broke in the database). One you did something with stops the undo."""
        mine = {c["key"]["id"] for c in changes if c["table"] == "items"}
        since = []
        for made in [c["key"]["id"] for c in changes if c["op"] == "insert" and c["table"] == "series"]:
            for row in self.conn.execute("SELECT * FROM items WHERE series_id = ? ORDER BY id", [made]).fetchall():
                if row["id"] in mine:
                    continue
                pinned = self.conn.execute("SELECT 1 FROM pins WHERE item_id = ?", [row["id"]]).fetchone()
                if row["status"] != "todo" or row["detached"] or pinned:
                    raise TimesSince(row["title"])
                since.append({"op": "insert", "table": "items", "key": {"id": row["id"]}, "after": dict(row)})
        return since

    def categories_kept(self, changes: list[dict[str, Any]]) -> set[int]:
        """The categories these changes made that stay: something else is in one, or you've changed it since (22 Dec:
        "One" made Physics, "Two" went in it, and undoing "One" broke in the database, with nothing undone)."""
        made = {c["key"]["id"]: c["after"] for c in changes if c["op"] == "insert" and c["table"] == "areas"}
        mine = {(c["table"], c["key"].get("id")) for c in changes}
        kept = {area for area, after in made.items() if self.fetch("areas", {"id": area}) != after}
        for table, area_of in (("items", "area_id"), ("series", "json_extract(template, '$.area_id')")):
            for area in made:
                found = self.conn.execute(f"SELECT id FROM {table} WHERE {area_of} = ?", [area]).fetchall()
                if any((table, r["id"]) not in mine for r in found):
                    kept.add(area)
        return kept

    def check_nothing_in(self, item_id: int, changes: list[dict[str, Any]]) -> None:
        """Nothing made since is a step of an item whose adding is undone."""
        mine = {(c["table"], c["key"].get("id")) for c in changes}
        for table, parent_of in (("items", "parent_id"), ("series", "json_extract(template, '$.parent_id')")):
            for row in self.conn.execute(f"SELECT id FROM {table} WHERE {parent_of} = ?", [item_id]).fetchall():
                if (table, row["id"]) not in mine:
                    title = (self.fetch("items", {"id": item_id}) or {}).get("title", "it")
                    raise PartOfIt(title)

    def as_now(self, changes: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The changes as an undo finds them today: with only the columns their tables have now (a column dropped since,
        items' `spread` on 14 Nov, isn't compared or put back) and without what only Friday's own jobs changed in a row
        since. `new`: the columns an update added to the table since."""
        final, found = last_of(changes), []
        for change in changes:
            table, key = change["table"], change["key"]
            now = self.fetch(table, key)
            if note_to_read(change):
                if again := read_again(change, now):
                    found.append(again)
                continue
            if shared(change) and now is not None and now != change.get("after"):
                own = with_its_part_back(change, now)
                if own is not None:  # else it's refused below: that part was changed again since
                    found.append({"op": "update", "table": table, "key": key, "before": own, "after": now})
                    continue
            if table == "sources" and now is not None:
                change = change | {s: as_read_since(change[s], now) for s in ("before", "after") if change.get(s)}
            columns = {r["name"] for r in self.conn.execute(f"PRAGMA table_info({table})")}
            left = final[row_of(change)].get("after")
            if now is not None and left is not None and (table != "series" or now["external_id"]):
                theirs = {c for c in JOBS_OWN.get(table, ()) if c in left and now[c] != left[c]}
                columns -= theirs
            sides = {
                s: {k: v for k, v in change[s].items() if k in columns} for s in ("before", "after") if change.get(s)
            }
            new = {c for c in now or {} if left is not None and c not in left}
            found.append(change | sides | {"new": new})
        return found

    def check_unchanged(self, change: dict[str, Any], later: "LaterCommands") -> None:
        """Refuse an undo of a row changed since. A column an update added since isn't in the change: only a later
        command that touched the row can have changed it (23 Dec, the audit: after such an update, no change made
        before it could be undone)."""
        table, key = change["table"], change["key"]
        now = self.fetch(table, key)
        expected = None if change["op"] == "delete" else change["after"]
        same = now == expected if now is None or expected is None else all(now[k] == v for k, v in expected.items())
        by = later.touching(table, key) if not same or change.get("new") else None
        if not same or (change.get("new") and by is not None and by.command != "undo"):
            raise StaleUndo(table, now or expected or change["before"], by)


def row_of(change: dict[str, Any]) -> str:
    return json.dumps([change["table"], change["key"]], sort_keys=True)


def last_of(changes: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {row_of(c): c for c in changes}


def one_each(changes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A shared list written several times by one command (each time of a repeat, moved), as one change."""
    first: dict[str, Any] = {}
    kept = []
    for change in changes:
        if not shared(change) or change["op"] == "delete":
            kept.append(change)
        elif row_of(change) in first:
            first[row_of(change)]["after"] = change["after"]
        else:
            first[row_of(change)] = dict(change)
            kept.append(first[row_of(change)])
    return kept


def made_item(change: dict[str, Any]) -> bool:
    return change["op"] == "insert" and change["table"] == "items"


def dropped(change: dict[str, Any], going: Set[tuple[str, Any]]) -> dict[str, Any]:
    """An item made, taken back by dropping it: out of its repeat, whose day it would otherwise stand for, and of a
    category or project made with it, which go."""
    made = change["after"]
    out = {"status": "dropped", "series_id": None}
    out |= {c: None for c, table in (("area_id", "areas"), ("parent_id", "items")) if (table, made[c]) in going}
    return change | {"op": "update", "before": made | out}


# Rows several commands, and some of Friday's jobs, each keep a part of their own in: undone, a change takes back its
# own and leaves the rest (24 Dec, the audit: "They're different" said of two pairs, the first's Undo was refused).
SHARED = {"friday_only_events", "events_kept", "events_through", "events_going", "events_you_go_to",
          "events_skipped", "event_holds_loose", "not_duplicates"}  # lists  # fmt: skip
ENTRIES = {"project_rest", "series_calendars", "event_holds", "event_ratings", "event_categories", "agent_tokens"}
# where a job may change your part too: then it stays as the job left it
JOBS_CHANGE = {"friday_only_events", "event_ratings"}


def shared(change: dict[str, Any]) -> bool:
    return change["table"] == "kv" and change["key"]["key"] in SHARED | ENTRIES


def parts(row: Row | None) -> dict[str, Any]:
    """A shared row's parts: a dict's entries, or a list's, each under its own words."""
    held = json.loads((row or {}).get("value") or "null") or {}
    return held if isinstance(held, dict) else {json.dumps(i): i for i in held}


def with_its_part_back(change: dict[str, Any], now: Row) -> Row | None:
    """A shared row with what a change added taken out and what it took out or changed put back; None when that very
    part was changed again since."""
    before, after, held = (parts(row) for row in (change.get("before"), change.get("after"), now))
    key = change["key"]["key"]
    for part in [*before, *(p for p in after if p not in before)]:
        if part in before and part in after and before[part] == after[part]:
            continue
        if (part in held) != (part in after) or without_use(held.get(part)) != without_use(after.get(part)):
            if key in JOBS_CHANGE:
                continue
            return None
        if part in before:
            held[part] = before[part]
        else:
            del held[part]
    return now | {"value": json.dumps(held if key in ENTRIES else list(held.values()))}


def without_use(part: Any) -> Any:
    """An assistant's token but for when it was last used, which each request notes."""
    return {k: v for k, v in part.items() if k != "last_used"} if isinstance(part, dict) else part


def as_read_since(row: Row, now: Row) -> Row:
    """A source as it was, with what its reads have noted in its settings since (READS_OWN)."""
    had, has = json.loads(row.get("config") or "{}"), json.loads(now.get("config") or "{}")
    if all(had.get(k) == has.get(k) for k in READS_OWN):
        return row
    kept = {k: v for k, v in had.items() if k not in READS_OWN} | {k: has[k] for k in READS_OWN if k in has}
    return row | {"config": now["config"] if kept == has else json.dumps(kept)}


def note_to_read(change: dict[str, Any]) -> bool:
    """A note for the next read of your calendars: all of them now, or one input again (its hash forgotten)."""
    if change["table"] == "kv":
        return change["key"]["key"] == "sync_now"
    return change["table"] == "raw_inputs" and (change.get("after") or {}).get("content_hash") == ""


def read_again(change: dict[str, Any], now: Row | None) -> dict[str, Any] | None:
    """Such a note, undone: taken back while it's still there; left again when a sync has taken it since, so your
    calendars are read as they're now set."""
    if now == change.get("after"):
        return change
    if change["table"] == "kv":
        gone = {"op": "delete", "table": "kv", "key": change["key"], "before": change.get("after") or change["before"]}
        return None if now else gone
    return change | {"op": "update", "before": now | {"content_hash": ""}, "after": now} if now else None


# Notes a command leaves for the next replan, which takes them (`next_stability` after a rule or pace change,
# `next_cold` after a picked way): gone by the time you undo, they're no reason to refuse it (26 Oct: undoing a rule
# after the plan refreshed always failed, "kv next_stability changed since").
PASSING = {"next_stability", "next_cold"}


def passing(change: dict[str, Any]) -> bool:
    return change["table"] == "kv" and change["key"].get("key") in PASSING


class LaterCommands:
    """The commands logged after one being undone, to name the one that changed a row since."""

    def __init__(self, conn: sqlite3.Connection, after_id: int, user_id: int):
        self.logged = conn.execute(
            "SELECT id, command, actor, undo FROM command_log WHERE user_id = ? AND id > ? AND undo IS NOT NULL "
            "AND undone_by IS NULL ORDER BY id DESC",
            [user_id, after_id],
        ).fetchall()

    def touching(self, table: str, key: Key) -> Later | None:
        return self.changed.get(row_of({"table": table, "key": key}))

    @cached_property
    def changed(self) -> dict[str, Later]:
        """Each row changed since, by the last command that did: an undo only when nothing else did, as what it undid is
        out of the way."""
        found: dict[str, Later] = {}
        for row in sorted(self.logged, key=lambda r: r["command"] == "undo"):  # newest first
            for change in json.loads(row["undo"]):
                found.setdefault(row_of(change), Later(row["id"], row["command"], row["actor"]))
        return found
