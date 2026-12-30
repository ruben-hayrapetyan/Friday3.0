"""Everywhere Friday writes down the number of a row, and one way to change them all (25 Dec, change 1). A computer
that had a Friday of its own numbered its to-dos 1, 2, 3, and so did the first of your devices: before it joins them,
what it has is numbered as its own (`Anew`), and what both had takes the others' numbers after (devices/twins.py).

A foreign key is found by asking the database; every other place is listed here: a column, or where in the JSON of one,
as a small function that reads it (`of`, `each`, `by`, `at`, `inside`). A place left out would point at another to-do,
so tests/devices/test_renumber.py runs every command there is and looks for a number that stayed."""

import json
import re
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from typing import Any

from friday.core import numbers
from friday.core.db import rows
from friday.core.numbers import NUMBERED

type Move = Callable[[str, int], int]  # a table and the number of a row of it: its number now
type Shape = Callable[[Any, Move], Any]  # a value and how its numbers move: the value with them moved
Row = dict[str, Any]


def of(table: str) -> Shape:
    """A number, or one written as text (a key of an object always is)."""

    def moved(value: Any, move: Move) -> Any:
        if isinstance(value, str) and value.isdecimal():
            return str(move(table, int(value)))
        return move(table, value) if isinstance(value, int) and not isinstance(value, bool) else value

    return moved


def as_is(value: Any, _: Move) -> Any:
    return value


def each(shape: Shape) -> Shape:
    """Every one of a list."""
    return lambda value, move: [shape(v, move) for v in value] if isinstance(value, list) else value


def those(shape: Shape) -> Shape:
    """A list of numbers, each there once: what two devices had both of is one."""

    def moved(value: Any, move: Move) -> Any:
        now = each(shape)(value, move)
        return now if now == value else list(dict.fromkeys(now))

    return moved


def by(name: Shape, value: Shape = as_is) -> Shape:
    """An object by number. What's said of the number it moves to already stands."""

    def moved(there: Any, move: Move) -> Any:
        if not isinstance(there, dict):
            return there
        names = {k: name(k, move) for k in there}
        stay = {k for k, now in names.items() if k == now}
        return {now: value(there[k], move) for k, now in names.items() if k == now or now not in stay}

    return moved


def named(shape: Shape) -> Shape:
    """A list of what has a name each. Of two that come to one name, what had it already stands."""

    def moved(value: Any, move: Move) -> Any:
        now = each(shape)(value, move)
        if now == value or not all(isinstance(v, dict) for v in value):
            return now
        stay = {a["name"] for a, b in zip(value, now, strict=True) if a["name"] == b["name"]}
        return [b for a, b in zip(value, now, strict=True) if a["name"] == b["name"] or b["name"] not in stay]

    return moved


def at(**shapes: Shape) -> Shape:
    """An object by its names; those not given have no number."""

    def moved(there: Any, move: Move) -> Any:
        if not isinstance(there, dict):
            return there
        return {k: shapes[k](v, move) if k in shapes else v for k, v in there.items()}

    return moved


def first(shape: Shape) -> Shape:
    """A list whose first is a number."""
    return lambda value, move: [shape(value[0], move), *value[1:]] if isinstance(value, list) and value else value


def inside(**patterns: str) -> Shape:
    """In a text, by table: what the pattern's group holds."""
    finds = [(table, re.compile(pattern)) for table, pattern in patterns.items()]

    def moved(value: Any, move: Move) -> Any:
        if not isinstance(value, str):
            return value
        for table, find in finds:
            value = find.sub(lambda m, t=table: f"{m[0][: m.start(1) - m.start()]}{move(t, int(m[1]))}"
                             f"{m[0][m.end(1) - m.start() :]}", value)  # fmt: skip
        return value

    return moved


def both(one: Shape, other: Shape) -> Shape:
    return lambda value, move: other(one(value, move), move)


def pin_or_event(value: Any, move: Move) -> Any:
    """What a block runs into: a lock, or, below zero, an event."""
    return -move("items", -value) if isinstance(value, int) and value < 0 else of("pins")(value, move)


AREA, ITEM, SERIES, SUGGESTION, VACATION = (of(t) for t in ("areas", "items", "series", "suggestions", "vacations"))
BLOCK = inside(items=r"^T(\d+)@")  # a block's key: T12@2026-10-19T14:00
RULE = inside(items=r"^you:project:(\d+):")  # the name of a rule one project has
RULES = named(at(name=RULE, scope=at(project=each(ITEM))))
# What Friday asks you about (commands/conflicts.py, decisions.py), by its key
ASKED = both(both(inside(items=r"(?:^|:)length:(\d+)$", suggestions=r"^suggestion:(\d+)$", pins=r"(?:^|:)lock:(\d+)$"),
                  inside(items=r"(?:^|:)lock:-(\d+)$")), inside(items=r"you:project:(\d+):"))  # fmt: skip
LOCK_KEPT = both(inside(items=r"^(\d+)@"), inside(items=r"@event:(\d+)$"))
BLOCKS = each(at(item_id=ITEM))
FEATURES = at(rules=by(RULE))

KV: dict[str, Shape] = {
    "archived_projects": by(ITEM, at(steps=those(ITEM), rules=RULES)),
    "asks_later": by(ASKED),
    "brought_in": by(as_is, by(ITEM)),  # by device
    "conflicts_answered": by(ASKED),
    "event_holds": by(ITEM, ITEM),
    "event_holds_loose": those(ITEM),
    "events_going": those(ITEM),
    "events_kept": those(ITEM),
    "events_skipped": those(ITEM),
    "events_through": those(ITEM),
    "friction": each(at(item_id=ITEM)),
    "friday_only_events": those(ITEM),
    "late_accepted": by(ITEM),
    "locks_kept": by(LOCK_KEPT),
    "not_duplicates": each(each(ITEM)),
    "ongoing_projects": by(SERIES),
    "order_choices": each(at(chose=ITEM, over=ITEM)),
    "planned_late": by(ITEM),
    "pointless_archived": by(ITEM),
    "project_options": by(ITEM),
    "project_order": by(ITEM, those(ITEM)),
    "project_rest": by(ITEM, ITEM),
    "provisional": at(blocks=each(first(ITEM))),
    "rule_readings": by(RULE),
    "rules_held": those(RULE),
    "rules_learned_free": those(RULE),
    "series_calendars": by(SERIES),
    "set_aside_twins": by(SUGGESTION, SUGGESTION),
    "step_waits": by(ITEM, those(ITEM)),
    "steps_any_time": those(ITEM),
    "suggestions_restored": those(SUGGESTION),
    "to_review": those(ITEM),
}
SETTINGS: dict[str, Shape] = {"exam_focus_each": by(ITEM), "rules": RULES}

# What a command was given, but for its `id`, whose each command's is its own (`NAMED_BY_ID`)
INPUT = at(
    after=those(ITEM), before=those(ITEM), block_key=BLOCK, depends_on_id=ITEM, from_id=ITEM, ids=those(ITEM),
    item_id=ITEM, item_ids=those(ITEM), key=both(ASKED, BLOCK), last_id=ITEM, name=RULE, parent_id=ITEM,
    pause=at(series_kept=those(SERIES)), pin_id=of("pins"), pin_ids=each(of("pins")), project_id=ITEM, replaces=ITEM,
    task_id=ITEM, text=inside(items=r"\bafter:T(\d+)\b"),
    unlock_pin_ids=each(of("pins")), entries=each(at(block_key=BLOCK, item_id=ITEM)),
    groups=each(at(keep=ITEM, drop=those(ITEM))),
)  # fmt: skip
NAMED_BY_ID: dict[str, str | None] = {
    "area_edit": "areas",
    **dict.fromkeys(("meal_edit", "meal_remove"), "meals"),
    **dict.fromkeys(("nap_edit", "nap_remove"), "naps"),
    **dict.fromkeys(("sleep_mark_edit", "sleep_mark_remove"), "sleep_marks"),
    **dict.fromkeys(("vacation_edit", "vacation_delete"), "vacations"),
    **dict.fromkeys(("suggestion_accept", "suggestion_reject", "suggestion_restore"), "suggestions"),
    **dict.fromkeys(("mac_write_start", "mac_written"), "event_writes"),
    **dict.fromkeys(("ongoing_add", "ongoing_delete", "ongoing_set", "series_add", "series_delete", "series_edit",
                     "series_end", "series_resume", "series_spacing", "series_stop"), "series"),
    # what only this device has, and numbers as ever: what it reads, and what it has read
    **dict.fromkeys(("compare_answer", "document_retry", "integration_disconnect", "integration_list_set",
                     "integration_set", "mail_retry", "reminder_written", "source_edit", "source_remove")),
}  # fmt: skip
SAID_BY_ID = NAMED_BY_ID | {"area_add": "areas", "repeat": "series"}  # what a command answered with
# The commands whose answer names a row in words: "T4 waits for T7"
IN_WORDS = {"depend", "stop", "undepend", "unpin", "unshove"}


def of_id(named: dict[str, str | None], command: str | None) -> Shape:
    """A command's `id`: a to-do's, but where it's said whose."""
    table = named.get(command or "", "items")
    return of(table) if table is not None else as_is


def input_of(command: str | None) -> Shape:
    """What a command was given."""
    whose = at(id=of_id(NAMED_BY_ID, command))
    if command == "settings_set":  # any setting's value, by its key
        return lambda v, move: v | {"value": SETTINGS.get(v.get("key"), as_is)(v.get("value"), move)}
    if command == "whatif_keep":
        return at(changes=each(change))
    return both(whose, INPUT)


def change(value: Any, move: Move) -> Any:
    """A command with what it was given, inside another's."""
    return at(input=input_of(value.get("command")))(value, move)


def result_of(command: str) -> Shape:
    whose = of_id(SAID_BY_ID, command)
    words = inside(items=r"\bT(\d+)\b") if command in IN_WORDS else as_is
    return at(
        id=whose, item=at(id=ITEM, parent_id=ITEM, series_id=SERIES, holds=at(id=ITEM)), item_id=ITEM, series_id=SERIES,
        created=those(ITEM), made=each(each(ITEM)), message=words, must_do=BLOCKS,
        vacation=at(id=VACATION, pause=at(series_kept=those(SERIES))),
    )  # fmt: skip


REPORT = at(
    allocation_finish=by(ITEM), goal_done_min=by(ITEM), last_day=by(ITEM), late_hours=by(ITEM), no_room=those(ITEM),
    no_room_hours=by(ITEM), overflow_hours=by(ITEM), quotas=by(ITEM), slack_minutes=by(ITEM), waiting=by(ITEM, ITEM),
    waiting_why=by(ITEM), wait_loops=each(each(ITEM)), range_matters=BLOCKS, rule_totals=by(RULE),
    conflicts=each(at(item_id=ITEM, pin_id=pin_or_event)), even_cut=at(hours=by(ITEM)),
    spacing=at(closer=by(ITEM), let_go=those(ITEM)), spacing_closer=by(ITEM, at(item_id=ITEM, series_id=SERIES)),
    changes=at(added=BLOCKS, moved=BLOCKS, removed=BLOCKS, inputs=each(change)),
)  # fmt: skip

# Columns that hold a number and aren't foreign keys, and those with some inside
COLUMNS: dict[str, dict[str, Shape]] = {
    "cards": {"input": INPUT, "origin": at(back=at(items=those(ITEM)))},
    "comparisons": {"plan_a": at(blocks=BLOCKS), "plan_b": at(blocks=BLOCKS), "features_a": FEATURES,
                    "features_b": FEATURES},
    "completions": {"item_id": ITEM},
    "plans": {"report": REPORT},
    "progress": {"block_key": BLOCK},
    "raw_inputs": {"counted": at(told=those(ITEM))},
    "series": {"template": at(area_id=AREA, parent_id=ITEM), "stopped_items": those(ITEM), "ended_items": those(ITEM)},
    "source_writes": {"item_id": ITEM},
    "sources": {"config": at(held=those(ITEM), removed=those(ITEM),
                             put_away=at(items=those(ITEM), series=those(SERIES)))},
    "suggestions": {"input": INPUT},
    "vacation_ticks": {"item_id": ITEM, "progress_id": of("progress")},
    "vacations": {"pause": at(series_kept=those(SERIES))},
}  # fmt: skip


def in_json(value: Any, shape: Shape, move: Move) -> Any:
    """A column's value as it's kept: JSON text is read, and written again only where a number in it moved."""
    if not isinstance(value, str) or value[:1] not in ("{", "["):
        return shape(value, move)
    was = json.loads(value)
    now = shape(was, move)
    return value if now == was else json.dumps(now)


class Places:
    """Where the numbers of this database are."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.columns: dict[str, dict[str, Shape]] = defaultdict(dict)
        self.whose: dict[str, dict[str, str]] = defaultdict(dict)  # those that name a row, and nothing else
        for table, shapes in COLUMNS.items():
            self.columns[table] |= shapes
        for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
            if table in NUMBERED:
                self.columns[table]["id"] = of(table)
            for key in rows(conn, f"PRAGMA foreign_key_list({table})"):
                if key["table"] in NUMBERED:
                    self.columns[table][key["from"]] = of(key["table"])
                    self.whose[table][key["from"]] = key["table"]

    def moved(self, table: str, row: Row, move: Move, key: str | None = None) -> Row:
        """A row with its numbers moved. A kept value's or a setting's by its `key`, where the row doesn't say."""
        if table in ("kv", "settings"):
            shapes = {"value": (KV if table == "kv" else SETTINGS).get(row.get("key", key), as_is)}
        elif table == "command_log":
            command = row["command"]
            shapes = {"input": input_of(command), "result": result_of(command), "undo": each(self.undo)}
        else:
            shapes = self.columns.get(table, {})
            if table in ("suggestions", "cards"):  # a command, with what it'd be given
                shapes = shapes | {"input": input_of(row.get("command"))}
        return {c: in_json(v, shapes[c], move) if c in shapes else v for c, v in row.items()}

    def only_numbers(self, table: str) -> bool:
        """Whether all a table has are the numbers of others' rows, each in a column of its own."""
        return self.columns[table].keys() == self.whose[table].keys() and table not in ("suggestions", "cards")

    def undo(self, change: Row, move: Move) -> Row:
        """One row as a command found it and left it."""
        table, key = change["table"], change["key"].get("key")
        return change | {side: self.moved(table, change[side], move, key) for side in ("key", "before", "after")
                         if change.get(side)}  # fmt: skip

    def rows(self) -> Iterator[tuple[str, Row]]:
        """Every row that may have one, with its `rowid`, but for the tables of `only_numbers`."""
        for table in (*(t for t in self.columns if not self.only_numbers(t)), "kv", "settings", "command_log"):
            for row in rows(self.conn, f"SELECT rowid AS at_row, * FROM {table}"):
                yield table, row


@contextmanager
def quick_to_find(conn: sqlite3.Connection) -> Iterator[None]:
    """While many rows come or get another number: whatever names one has to be found, and without an index that's each
    block of every plan looked at, for every to-do. So each column that names a row has one meanwhile. Within a
    transaction, whose end without it all done takes them along."""
    missing = []
    for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        found = conn.execute(f"PRAGMA index_list({table})").fetchall()
        first = [conn.execute(f"PRAGMA index_info({i['name']})").fetchone()["name"] for i in found if not i["partial"]]
        for named in {k["from"] for k in conn.execute(f"PRAGMA foreign_key_list({table})")} - set(first):
            missing.append((f"{table}_moving_{named}", f"{table} ({named})"))
    for index, on in missing:
        conn.execute(f"CREATE INDEX {index} ON {on}")
    yield
    for index, _ in missing:
        conn.execute(f"DROP INDEX {index}")


def renumber(conn: sqlite3.Connection, move: Move) -> None:
    """Every number of a row, wherever it's written, as `move` says. A row that takes the number of one that's there
    already is that one: what's said of it is said of the other, and it's gone. Within a transaction."""
    conn.execute("PRAGMA defer_foreign_keys = ON")
    with quick_to_find(conn):
        places = Places(conn)
        for table in places.columns:
            if places.only_numbers(table):
                all_at_once(conn, table, places.whose[table], move)
        one_by_one(conn, places, move)


def all_at_once(conn: sqlite3.Connection, table: str, columns: Mapping[str, str], move: Move) -> None:
    """A table that only names rows, by column and whose: a year of plans is 300,000 blocks. One that comes to say what
    another says already goes."""
    conn.execute(
        "CREATE TEMP TABLE IF NOT EXISTS moves (whose TEXT, was INTEGER, now INTEGER, PRIMARY KEY (whose, was))"
    )
    conn.execute("DELETE FROM moves")
    for column, whose in columns.items():
        for (was,) in conn.execute(f"SELECT DISTINCT {column} FROM {table} WHERE {column} IS NOT NULL").fetchall():
            if (now := move(whose, was)) != was:
                conn.execute("INSERT OR IGNORE INTO moves VALUES (?, ?, ?)", [whose, was, now])
    moved = {c: f"SELECT now FROM moves WHERE whose = '{whose}' AND was = {c}" for c, whose in columns.items()}
    some = " OR ".join(f"EXISTS ({found})" for found in moved.values())
    conn.execute(f"UPDATE OR IGNORE {table} SET {', '.join(f'{c} = coalesce(({f}), {c})' for c, f in moved.items())} "
                 f"WHERE {some}")  # fmt: skip
    conn.execute(f"DELETE FROM {table} WHERE {some}")


def one_by_one(conn: sqlite3.Connection, places: "Places", move: Move) -> None:
    gone = list[tuple[str, int]]()
    for table, row in places.rows():
        at_row = row.pop("at_row")
        now = places.moved(table, row, move)
        changed = {c: v for c, v in now.items() if v != row[c]}
        if "id" in changed and conn.execute(f"SELECT 1 FROM {table} WHERE id = ?", [changed["id"]]).fetchone():
            gone.append((table, row["id"]))
            continue
        if (
            changed
            and not conn.execute(
                f"UPDATE OR IGNORE {table} SET {', '.join(f'{c} = ?' for c in changed)} WHERE rowid = ?",
                [*changed.values(), at_row],
            ).rowcount
        ):  # the other has this already: a timer that runs, a day it was ticked
            conn.execute(f"DELETE FROM {table} WHERE rowid = ?", [at_row])
    for table, number in gone:  # only now: what named it names the other
        conn.execute(f"DELETE FROM {table} WHERE id = ?", [number])


class Anew:
    """This device's own numbers for all it has from before it was one of several, in the order they were given; also
    for a row that's gone and only its Undo knows. Those it gave as a device already stay."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        mine = numbers.device(conn)
        assert mine is not None, "this Friday has no number among devices"
        self.conn, self.low = conn, mine * numbers.EACH
        self.last = {table: numbers.last_given(conn, table, self.low) for table in NUMBERED}
        self.now: dict[tuple[str, int], int] = {}
        for table in sorted(NUMBERED):
            for (number,) in conn.execute(f"SELECT id FROM {table} ORDER BY id").fetchall():
                self(table, number)

    def __call__(self, table: str, number: int) -> int:
        if number <= 0 or self.low < number < self.low + numbers.EACH:
            return number
        if (table, number) not in self.now:
            self.last[table] += 1
            self.now[table, number] = self.last[table]
        return self.now[table, number]

    def keep(self) -> None:
        """What's given next comes after these."""
        for table, last in self.last.items():
            numbers.keep_last(self.conn, table, last)


def anew(conn: sqlite3.Connection) -> None:
    move = Anew(conn)
    renumber(conn, move)
    move.keep()


def naming(table: str, key: str, value: Any, mine: Callable[[str, int], bool]) -> Any:
    """What of a setting or a kept list names a row that's `mine`; None where nothing does."""
    shape = (KV if table == "kv" else SETTINGS).get(key)
    if shape is None or not isinstance(value, dict | list):
        return None

    def names(entry: Any) -> bool:
        found = []

        def seen(of_table: str, number: int) -> int:
            found.append(mine(of_table, number))
            return number

        shape(entry, seen)
        return any(found)

    if isinstance(value, dict):
        return {k: v for k, v in value.items() if names({k: v})} or None
    return [v for v in value if names([v])] or None


def beside(theirs: Any, ours: Any) -> Any:
    """What this device brings of a setting or a kept list, beside what the others have."""
    if isinstance(ours, dict):
        return ours | (theirs or {})
    names = {v.get("name") for v in theirs or [] if isinstance(v, dict)} - {None}
    return [*(theirs or []), *(v for v in ours if v not in (theirs or []) and
              not (isinstance(v, dict) and v.get("name") in names))]  # fmt: skip
