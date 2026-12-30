"""The numbers of rows your devices keep in step (25 Dec, change 1): each device numbers its own, so two of them never
give one number to different things. Device 7's to-dos are 7,000,000,001 and on. A Friday that has no number among
devices numbers as it always did, 1, 2, 3.

What each device makes by itself, and would make the same, has one number wherever it's made (`alike`): Wednesday's Gym,
made ahead by your phone and your laptop, is one Gym."""

import json
import secrets
import sqlite3
import zlib
from collections.abc import Mapping, Sequence
from datetime import date
from hashlib import blake2b
from typing import Any

from friday.core import among
from friday.core.db import one

EACH = 1_000_000_000
MOST_DEVICES = 4_000_000  # of all there could be: a new one picks any
ALIKE = 2**52  # and up to 2**53, the last whole number a page's JavaScript holds
FIRST_DAY = date(2000, 1, 1).toordinal()

NUMBERED = {
    "areas", "items", "series", "dependencies", "pins", "progress", "completions", "meals", "naps", "sleep_marks",
    "vacations", "vacation_ticks", "pace_periods", "zones", "event_writes", "suggestions",
}  # fmt: skip
# What makes a row the same thing on any device, where that's known
SAME = {
    "areas": ("name",),
    "items": ("series_id", "occurrence_date", "occurrence_n"),
    "dependencies": ("item_id", "depends_on_id"),
    "progress": ("item_id", "block_key"),  # what the night assumed, or you answered, of one block
    "vacation_ticks": ("date", "item_id"),
}


def device(conn: sqlite3.Connection) -> int | None:
    """This device's number, or None for a Friday on its own."""
    return among.get(conn, among.NUMBER)


def begin(conn: sqlite3.Connection, number: int | None = None) -> None:
    """Rows from now on are numbered as this device's: `number`, or any, where it has none yet."""
    if number is None:
        if device(conn) is not None:
            return
        number = 1 + secrets.randbelow(MOST_DEVICES)
    if not 0 < number <= MOST_DEVICES:
        raise ValueError(f"{number} isn't a device's number")
    if device(conn) not in (None, number):
        raise ValueError(f"this is device {device(conn)} already")
    among.put(conn, among.NUMBER, number)


def alike(table: str, same: Sequence[Any]) -> int | None:
    """The one number of a thing every device makes the same. A repeat's times go by day within it, as they do when
    they're numbered one after the other."""
    if table != "items":
        return ALIKE + hashed([table, *same])
    series, day, nth = same
    days = date.fromisoformat(day).toordinal() - FIRST_DAY
    if not (0 <= days < 2**16 and 0 <= nth < 2**6):
        return None
    return ALIKE + ((zlib.crc32(str(series).encode()) % 2**30) << 22) + (days << 6) + nth


def as_read(conn: sqlite3.Connection, what: str) -> int | None:
    """The one number of what two of your devices each read for themselves (a class, from the Google calendar both
    have), by its id where it's from; None in a Friday on its own."""
    return ALIKE + hashed(["read", what]) if device(conn) is not None else None


def hashed(what: Sequence[Any]) -> int:
    return int.from_bytes(blake2b(json.dumps(what).encode(), digest_size=8).digest()) % ALIKE


def in_order(of: str = "event_writes") -> str:
    """SQL for the order changes to your calendars were made in, on whichever device: by the minute, then by how many
    the device knew of, its own and the others' (`number_for`). One made alike on each is a time's first."""
    return f"{of}.queued_utc, iif({of}.id < {ALIKE}, {of}.id % {EACH}, 0), {of}.id"


def place_of(write: Mapping[str, Any]) -> tuple[str, int, int]:
    """`in_order` of one row."""
    return write["queued_utc"], write["id"] % EACH if write["id"] < ALIKE else 0, write["id"]


def number_for(conn: sqlite3.Connection, table: str, values: Mapping[str, Any], read: int | None = None) -> int | None:
    """The number of a row about to be made; None leaves it to SQLite, as in a Friday on its own. `read`: the one it has
    on any device that reads it (`as_read`)."""
    if table not in NUMBERED or values.get("id") is not None or (mine := device(conn)) is None:
        return None
    if read is not None and not one(conn, f"SELECT 1 FROM {table} WHERE id = ?", [read]):
        return read
    same = [values.get(column) for column in SAME.get(table, ())]
    # a new event for a calendar is one, whichever device made that time of its repeat ahead; the first said of it, so
    # nothing it's to come after (`in_order`)
    makes_it = table == "event_writes" and values["op"] == "save" and values["calendar_id"]
    if makes_it and values["item_id"] >= ALIKE and not written(conn, values["item_id"]):
        same = [values["item_id"], values["calendar_id"]]
    if same and None not in same:
        found = alike(table, same)
        if found is not None and not one(conn, f"SELECT 1 FROM {table} WHERE id = ?", [found]):
            return found
    low = mine * EACH
    last = last_given(conn, table, low)
    if table == "event_writes":  # after every one known here, so which came later shows (`in_order`, `after_known`)
        known = one(conn, "SELECT max(id % ?) AS n FROM event_writes WHERE id < ?", [EACH, ALIKE])
        last = max(last, low + ((known["n"] if known else None) or 0))
    keep_last(conn, table, last + 1)
    return last + 1


KNOWN = "known"  # `among`: when the latest change to a calendar was made that was here and is no more


def replaced(conn: sqlite3.Connection, write: Mapping[str, Any]) -> None:
    """A change to a calendar goes from here, for another in its place perhaps: that one is after it all the same (26
    Dec: kept only in Friday just as the other computer moved it, the event was gone from both)."""
    if (mine := device(conn)) is None:
        return
    keep_last(
        conn, "event_writes", max(last_given(conn, "event_writes", mine * EACH), mine * EACH + place_of(write)[1])
    )
    among.put(conn, KNOWN, max(write["queued_utc"], among.get(conn, KNOWN, "")))


def after_known(conn: sqlite3.Connection, user_id: int, now_text: str) -> str:
    """When a change to a calendar made now is said to be made: after all those known here, also where the clock of the
    device they were made on is ahead of this one's."""
    if device(conn) is None:
        return now_text
    there = one(conn, "SELECT max(queued_utc) AS at FROM event_writes WHERE user_id = ?", [user_id])
    return max(now_text, (there["at"] if there else None) or "", among.get(conn, KNOWN, ""))


def written(conn: sqlite3.Connection, item_id: int) -> bool:
    return one(conn, "SELECT 1 FROM event_writes WHERE item_id = ?", [item_id]) is not None


def last_given(conn: sqlite3.Connection, table: str, low: int) -> int:
    """The last number given a row of this table by the device whose numbers begin at `low`; `low` where none was."""
    kept = one(conn, "SELECT last FROM numbered WHERE tbl = ?", [table])
    there = one(conn, f"SELECT max(id) AS last FROM {table} WHERE id BETWEEN ? AND ?", [low, low + EACH - 1])
    return max(low, kept["last"] if kept else 0, (there["last"] if there else None) or 0)


def keep_last(conn: sqlite3.Connection, table: str, last: int) -> None:
    conn.execute("INSERT INTO numbered (tbl, last) VALUES (?, ?) ON CONFLICT (tbl) DO UPDATE SET last = excluded.last",
                 [table, last])  # fmt: skip
