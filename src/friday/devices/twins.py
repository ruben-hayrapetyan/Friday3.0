"""What a computer that joins and your other devices both had, each from before: there once (25 Dec, change 1). By then
what it brings has numbers of its own (devices/renumber.py) and theirs has been heard; each pair found here takes their
number, so what was said of either is said of the one: the time you put in on both, what waits for it, its lock.

The same thing: a tag of one name; a repeat of one calendar, or of one name, rule and time; a time of such a repeat; an
event of one calendar, whatever you called it; and a to-do, a project or an event of one name with the same dates, in
the same project. One with no date only while both are still to do: milk bought last month isn't this week's. And
whatever became of it, one made in the same minute: this computer was set up from a copy of the other."""

import json
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Container, Hashable, Iterable, Mapping
from typing import Any

from friday.core.db import rows
from friday.core.numbers import NUMBERED
from friday.devices.renumber import renumber

Row = dict[str, Any]
WHAT_IT_NAMES = ("areas", "series", "items")  # found one after the other: a to-do's project first, then what's in it
OWN = {"id", "user_id", "created_utc", "updated_utc"}  # of two rows that say the same, not the same


class Twins:
    def __init__(self, conn: sqlite3.Connection, user_id: int = 1) -> None:
        self.conn, self.user_id = conn, user_id
        self.theirs = {(tbl, json.loads(key)[0]) for tbl, key in conn.execute("SELECT DISTINCT tbl, key FROM in_step")}
        self.now: dict[tuple[str, int], int] = {}

    def __call__(self, table: str, number: int) -> int:
        return self.now.get((table, number), number)

    def both(self, table: str, of: Callable[[Row], Hashable | None], found: Iterable[Row] | None = None) -> None:
        """Pairs theirs and ours that are the same by `of`, one to one in the order they were made."""
        if found is None:
            found = rows(self.conn, f"SELECT * FROM {table} WHERE user_id = ? ORDER BY id", [self.user_id])
        taken = {theirs for (of_table, _), theirs in self.now.items() if of_table == table}
        free, ours = defaultdict[Hashable, list[int]](list), list[tuple[Hashable, int]]()
        for row in found:
            same = of(row)
            if same is None or (table, row["id"]) in self.now:
                continue
            if (table, row["id"]) not in self.theirs:
                ours.append((same, row["id"]))
            elif row["id"] not in taken:
                free[same].append(row["id"])
        for same, number in ours:
            if free[same]:
                self.now[table, number] = free[same].pop(0)


def called(title: Any) -> str:
    return " ".join(str(title or "").split()).casefold()


def of_a_repeat(row: Row) -> Hashable | None:
    if row["external_id"]:  # a calendar's
        return row["external_id"]
    template = json.loads(row["template"])
    at = row["dtstart_local"][11:16] if template.get("when", template.get("when_kind")) == "fixed" else None
    return called(template.get("title")), row["rrule"], row["per_window"], at


def one_of_each(conn: sqlite3.Connection, name: Callable[[str], str], theirs_on: Mapping[int, str],
                ours_on: Mapping[int, str], stands: Mapping[int, Row], user_id: int = 1) -> set[int]:  # fmt: skip
    """What both had is theirs. `name`: a tag's own, without what tells it from theirs while both are there; `theirs_on`
    and `ours_on`: the calendar event each event here is, by its id there; `stands`: what of an event here stands all
    the same. The events, to-dos and projects that were both's, by their numbers now."""
    twins = Twins(conn, user_id)
    twins.both("areas", lambda r: name(r["name"]).strip().casefold())
    twins.both("series", of_a_repeat)
    items = rows(conn, "SELECT * FROM items WHERE user_id = ? ORDER BY id", [user_id])

    def time_of_a_repeat(row: Row) -> Hashable | None:
        same = (twins("series", row["series_id"] or 0), row["occurrence_date"], row["occurrence_n"])
        return None if not same[0] or None in same else same

    def on_a_calendar(row: Row) -> Hashable | None:
        return (theirs_on if ("items", row["id"]) in twins.theirs else ours_on).get(row["id"])

    def alike(row: Row) -> tuple[Hashable, ...]:
        dates = (row["start_utc"], row["end_utc"], row["due_utc"])
        return called(row["title"]), row["when_kind"], row["preset"] == "Project", twins("items", inside(row)), dates

    def copied(row: Row) -> Hashable:
        return *alike(row), twins("series", row["series_id"] or 0), row["created_utc"]

    def dated(row: Row) -> Hashable | None:
        *_, dates = alike(row)
        if row["series_id"] is not None or row["status"] not in ("todo", "done") or (
            not any(dates) and row["status"] != "todo"
        ):  # fmt: skip
            return None
        return alike(row)

    def inside(row: Row) -> int:
        return row["parent_id"] or 0

    twins.both("items", time_of_a_repeat, items)
    # of two that are one event there, one you still have is theirs that they still have
    twins.both("items", on_a_calendar, sorted(items, key=lambda row: (row["status"] != "todo", row["id"])))
    for level in by_level(items):  # a project's own twin is known before its steps are looked at
        twins.both("items", copied, level)
        twins.both("items", dated, level)
    pairs = {number: theirs for (table, number), theirs in twins.now.items() if table == "items"}
    said_of_both(conn, pairs, {row["id"]: row for row in items}, ours_on.keys(), stands)
    if twins.now:
        renumber(conn, twins)
    the_same_again(conn, twins, user_id)
    return {*pairs.values()}


def by_level(items: list[Row]) -> Iterable[list[Row]]:
    """The projects and what's in none, then what's in those, and so on."""
    level, of = {None}, defaultdict[int | None, list[Row]](list)
    known = {row["id"] for row in items}
    for row in items:
        of[row["parent_id"] if row["parent_id"] in known else None].append(row)
    while found := [row for parent in level for row in of[parent]]:
        yield sorted(found, key=lambda row: row["id"])
        level = {row["id"] for row in found}


GUESSES = ("estimate", "preset")
LENGTH = ("amount", "duration_units", "min_units", "ideal_units", "max_units", "duration_source", "your_estimate_units",
          "friday_estimate_units", "estimate_detail")  # fmt: skip


def as_one(conn: sqlite3.Connection, pairs: Mapping[int, int], stands: Mapping[int, Row], user_id: int = 1) -> None:
    """Events of this device that are your others' too, by whose number is which (commands/places.made_there), and what
    `stands` of each as it is here."""
    items = rows(conn, "SELECT * FROM items WHERE user_id = ?", [user_id])
    said_of_both(conn, pairs, {row["id"]: row for row in items}, pairs.keys(), stands)
    renumber(conn, lambda table, number: pairs.get(number, number) if table == "items" else number)


def said_of_both(
    conn: sqlite3.Connection,
    pairs: Mapping[int, int],
    items: Mapping[int, Row],
    read: Container[int],
    stands: Mapping[int, Row],
) -> None:
    """Where they differ, theirs stands; but what's done on either is done, and what only this one says of it (a note,
    a tag, a length you gave) is kept. Where an event is, of one `read` off a calendar, is that calendar's to say; and
    what's still on its way there from here `stands` (commands/taken_back.on_its_way)."""
    for number, theirs in pairs.items():
        mine, there = items[number], items[theirs]
        kept = ("notes", "area_id", "color", *(() if number in read else ("location",)))
        now = {c: mine[c] for c in kept if there[c] in (None, "")}
        if there["status"] == "todo" and mine["status"] == "done":
            now |= {c: mine[c] for c in ("status", "completed_utc")}
        if there["amount"] == mine["amount"] == "fixed" and there["duration_source"] in GUESSES and (
            mine["duration_source"] not in GUESSES
        ):  # fmt: skip
            now |= {c: mine[c] for c in LENGTH}
        if there["status"] == "todo" or mine["status"] == "todo":
            now |= stands.get(number, {})
        now = {c: v for c, v in now.items() if v != there[c]}
        if now:
            conn.execute(f"UPDATE items SET {', '.join(f'{c} = ?' for c in now)} WHERE id = ?", [*now.values(), theirs])


def the_same_again(conn: sqlite3.Connection, before: Twins, user_id: int) -> None:
    """Whatever else both say word for word: the lunch you had on Tuesday, a lock on one to-do at one time, a break."""
    twins = Twins(conn, user_id)
    for table in sorted(NUMBERED - {*WHAT_IT_NAMES, "event_writes", "suggestions"}):
        twins.both(table, lambda row: tuple((c, v) for c, v in row.items() if c not in OWN))
    if twins.now:
        renumber(conn, twins)
