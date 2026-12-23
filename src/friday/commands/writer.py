"""Every database write a command makes, recorded so the command can be undone (DESIGN §9.2).

Undo data is the list of changes: an insert is undone by deleting the row, an update by restoring the row before,
a delete by inserting the full row again. Undo applies only if every row still looks as the command left it.
"""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from friday.core.db import one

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


class StaleUndo(ValueError):
    def __init__(self, table: str, key: Key, by: str | None):
        later = f"; undo {by} first" if by else ""
        super().__init__(f"{table} {key} changed since{later}")
        self.table, self.key, self.by = table, key, by


class PartOfIt(StaleUndo):
    """Undoing the adding of a project that steps were added to since: they're in it."""

    def __init__(self, table: str, key: Key, title: str):
        super().__init__(table, key, None)
        self.args = (f"you've added to {title} since: undo that first, or delete {title} instead",)


class TimesSince(StaleUndo):
    """Undoing the adding of a repeat, with one of the times Friday made since then changed or done by you."""

    def __init__(self, key: Key, title: str):
        super().__init__("items", key, None)
        self.args = (f"you've changed a time of {title} that came since: end it or delete it instead",)


class WorkSince(StaleUndo):
    def __init__(self, table: str, key: Key, by: str | None):
        super().__init__(table, key, by)
        self.args = ("you've worked on it since (that time would go too): drop it instead, or mark it done",)


def key_columns(table: str) -> tuple[str, ...]:
    return TABLE_KEYS.get(table, ("id",))


def where(key: Key) -> tuple[str, list[Any]]:
    return " AND ".join(f"{column} = ?" for column in key), list(key.values())


class Writer:
    def __init__(self, conn: sqlite3.Connection, user_id: int):
        self.conn = conn
        self.user_id = user_id
        self.changes: list[dict[str, Any]] = []

    def fetch(self, table: str, key: Key) -> Row | None:
        clause, params = where(key)
        return one(self.conn, f"SELECT * FROM {table} WHERE {clause}", params)

    def insert(self, table: str, values: Row) -> int:
        values = {"user_id": self.user_id} | values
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
        self.changes.append({"op": "delete", "table": table, "key": key, "before": before})

    def upsert(self, table: str, key: Key, values: Row) -> None:
        if self.fetch(table, key) is None:
            self.insert(table, key | values)
        else:
            self.update(table, key, values)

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

    def revert(self, changes: list[dict[str, Any]], later_writer: "LaterCommands") -> None:
        """Undo `changes`, newest first, through this writer so the undo can itself be undone."""
        changes = [self.as_now(c) for c in changes]
        kept = self.categories_kept(changes)
        changes = [c for c in changes if not (c["table"] == "areas" and c["key"].get("id") in kept)]
        changes += self.times_since(changes)
        final: dict[str, dict[str, Any]] = {}  # a command may write one row twice; its last write is what to find
        for change in changes:
            final[json.dumps([change["table"], change["key"]], sort_keys=True)] = change
        taken = {key for key, change in final.items() if self.taken(change)}  # nothing to put back
        changes = [c for c in changes if json.dumps([c["table"], c["key"]], sort_keys=True) not in taken]
        for key, change in final.items():
            if key not in taken:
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
                        raise WorkSince(table, key, None)
        for change in reversed(changes):
            table, key = change["table"], change["key"]
            if change["op"] == "insert":
                self.delete(table, key)
            elif change["op"] == "update":
                noted = {k for k in NOTED.get(table, ()) if change["before"].get(k) == change["after"].get(k)}
                self.update(table, key, {k: v for k, v in change["before"].items() if k not in key and k not in noted})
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
                    raise TimesSince({"id": row["id"]}, row["title"])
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
                    raise PartOfIt(table, {"id": row["id"]}, title)

    def as_now(self, change: dict[str, Any]) -> dict[str, Any]:
        """A change with only the columns its table has now: a column dropped since (items' `spread`, 14 Nov) isn't
        compared or put back, so a change from before can still be undone."""
        columns = {r["name"] for r in self.conn.execute(f"PRAGMA table_info({change['table']})")}
        return change | {
            side: {k: v for k, v in change[side].items() if k in columns}
            for side in ("before", "after")
            if isinstance(change.get(side), dict)
        }

    def taken(self, change: dict[str, Any]) -> bool:
        """Whether a change is a note for one of Friday's jobs, taken since or as good as."""
        if change["table"] != "kv":
            return False
        asked = change["key"].get("key") == READ_NOW
        return change["key"].get("key") in PASSING or (
            asked and self.fetch("kv", change["key"]) != (None if change["op"] == "delete" else change["after"])
        )

    def check_unchanged(self, change: dict[str, Any], later: "LaterCommands") -> None:
        now = self.fetch(change["table"], change["key"])
        expected = None if change["op"] == "delete" else change["after"]
        if now is not None and expected is not None:
            now = now | {k: expected.get(k) for k in NOTED.get(change["table"], ())}
        if now != expected:
            raise StaleUndo(change["table"], change["key"], later.touching(change["table"], change["key"]))


# Notes a command leaves for the next replan, which takes them (`next_stability` after a rule or pace change,
# `next_cold` after a picked way): gone by the time you undo, they're no reason to refuse it (26 Oct: undoing a rule
# after the plan refreshed always failed, "kv next_stability changed since").
PASSING = {"next_stability", "next_cold"}

# The ask for a reading of your calendars, which the next reading takes: gone by then it's no reason to refuse either
# (23 Dec, the audit: a calendar switched off couldn't be undone a minute later, "kv sync_now changed since"). Still
# there, it's taken back with the rest.
READ_NOW = "sync_now"


# What Friday's jobs note on a row of yours by themselves: how sending a change to its calendar went, how reading a
# calendar did. It's no change since, and stays as it is (23 Dec, the audit: with no internet, moving an event couldn't
# be undone a minute later).
NOTED = {"event_writes": ("tries", "error"), "sources": ("last_sync_utc", "last_error", "failures")}


class LaterCommands:
    """The commands logged after one being undone, to name the one that changed a row since."""

    def __init__(self, conn: sqlite3.Connection, after_id: int, user_id: int):
        self.logged = conn.execute(
            "SELECT id, command, undo FROM command_log WHERE user_id = ? AND id > ? AND undo IS NOT NULL "
            "AND undone_by IS NULL ORDER BY id DESC",
            [user_id, after_id],
        ).fetchall()

    def touching(self, table: str, key: Key) -> str | None:
        for row in self.logged:
            if any(c["table"] == table and c["key"] == key for c in json.loads(row["undo"])):
                return f"C{row['id']} ({row['command']})"
        return None
