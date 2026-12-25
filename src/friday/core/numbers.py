"""The numbers of rows your devices keep in step (25 Dec, change 1): each device numbers its own, so two of them never
give one number to different things. Device 7's to-dos are 7,000,000,001 and on. A Friday that has no number among
devices numbers as it always did, 1, 2, 3.

What each device makes by itself, and would make the same, has one number wherever it's made (`alike`): Wednesday's Gym,
made ahead by your phone and your laptop, is one Gym."""

import json
import sqlite3
import zlib
from collections.abc import Mapping, Sequence
from datetime import date
from hashlib import blake2b
from typing import Any

from friday.core.db import one

EACH = 1_000_000_000
MOST_DEVICES = 4_000_000  # of all there could be: a new one picks any (page/start.py)
ALIKE = 2**52  # and up to 2**53, the last whole number a page's JavaScript holds
DEVICE = "device"  # kv
FIRST_DAY = date(2000, 1, 1).toordinal()

NUMBERED = {
    "areas", "items", "series", "dependencies", "pins", "progress", "completions", "meals", "naps", "sleep_marks",
    "vacations", "vacation_ticks", "pace_periods", "zones",
}  # fmt: skip
# What makes a row the same thing on any device, where that's known
SAME = {
    "areas": ("name",),
    "items": ("series_id", "occurrence_date", "occurrence_n"),
    "dependencies": ("item_id", "depends_on_id"),
    "progress": ("item_id", "block_key"),  # what the night assumed, or you answered, of one block
    "vacation_ticks": ("date", "item_id"),
}


def device(conn: sqlite3.Connection, user_id: int = 1) -> int | None:
    """This device's number, or None for a Friday on its own."""
    found = one(conn, "SELECT value FROM kv WHERE user_id = ? AND key = ?", [user_id, DEVICE])
    return json.loads(found["value"]) if found else None


def begin(conn: sqlite3.Connection, number: int, user_id: int = 1) -> None:
    """Rows from now on are numbered as this device's."""
    if not 0 < number <= MOST_DEVICES:
        raise ValueError(f"{number} isn't a device's number")
    mine = device(conn, user_id)
    if mine not in (None, number):
        raise ValueError(f"this is device {mine} already")
    if mine is None:
        conn.execute("INSERT INTO kv (user_id, key, value) VALUES (?, ?, ?)", [user_id, DEVICE, json.dumps(number)])


def alike(table: str, same: Sequence[Any]) -> int | None:
    """The one number of a thing every device makes the same. A repeat's times go by day within it, as they do when
    they're numbered one after the other."""
    if table != "items":
        return ALIKE + int.from_bytes(blake2b(json.dumps([table, *same]).encode(), digest_size=8).digest()) % ALIKE
    series, day, nth = same
    days = date.fromisoformat(day).toordinal() - FIRST_DAY
    if not (0 <= days < 2**16 and 0 <= nth < 2**6):
        return None
    return ALIKE + ((zlib.crc32(str(series).encode()) % 2**30) << 22) + (days << 6) + nth


def number_for(conn: sqlite3.Connection, table: str, values: Mapping[str, Any]) -> int | None:
    """The number of a row about to be made; None leaves it to SQLite, as in a Friday on its own."""
    if table not in NUMBERED or values.get("id") is not None or (mine := device(conn)) is None:
        return None
    same = [values.get(column) for column in SAME.get(table, ())]
    if same and None not in same:
        found = alike(table, same)
        if found is not None and not one(conn, f"SELECT 1 FROM {table} WHERE id = ?", [found]):
            return found
    low = mine * EACH
    kept = one(conn, "SELECT last FROM numbered WHERE tbl = ?", [table])
    there = one(conn, f"SELECT max(id) AS last FROM {table} WHERE id BETWEEN ? AND ?", [low, low + EACH - 1])
    last = max(low, kept["last"] if kept else 0, (there["last"] if there else None) or 0)
    conn.execute(
        "INSERT INTO numbered (tbl, last) VALUES (?, ?) ON CONFLICT (tbl) DO UPDATE SET last = excluded.last",
        [table, last + 1],
    )
    return last + 1
