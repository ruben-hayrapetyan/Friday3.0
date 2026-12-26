"""The calendars your other devices have, and what's on them (25 Dec, change 1). A phone's page can't see your Google
calendars, nor a second computer the first one's Mac calendars: the device that can says which calendar each event is
on (`event_places`) and what calendars there are (kv `calendars_of`), and every other one shows it, plans by it, and
queues what you change for that device to send (commands/places.py). What waits in the Inbox goes the same way
(`ASKED`). Nothing here on a Friday of its own."""

import json
import sqlite3
from typing import NamedTuple

from friday.core import numbers
from friday.core.db import one, rows

CALENDARS_OF = "calendars_of"  # kv: each device's calendars, by its number
ITS_CARD = ("id", "user_id", "batch", "command", "input", "quotes", "confidence", "duplicate_of", "status",
            "created_utc", "decided_utc", "item_id")  # fmt: skip
# What waits in the Inbox, or did (a table, in SQL): the suggestions of what this device reads itself, and the cards of
# what another does (commands/cards.py), which have an `origin` instead of an input here.
ASKED = (
    f"(SELECT {', '.join(ITS_CARD)}, raw_input_id, NULL AS origin FROM suggestions UNION ALL "
    f"SELECT {', '.join(ITS_CARD)}, NULL, origin FROM cards "
    "WHERE device IS NOT (SELECT CAST(value AS INTEGER) FROM among WHERE name = 'number'))"
)


class Listed(NamedTuple):
    """One calendar of another device's."""

    device: int
    id: str
    name: str
    kind: str  # "gcal", "mac" or "ics", as sources have it
    on: bool  # Friday reads it there
    hidden: bool  # you hid it, and it's read no more
    writable: bool  # a new event may be made on it
    saves: bool  # what you change goes back to it
    color: str | None
    account: str | None
    accounts: list[str]  # every one it's seen through
    type: str | None  # as the Mac has it: "caldav", "exchange"


class Place(NamedTuple):
    """Where an event is, on another device's calendars."""

    calendar: Listed | None
    event_id: str | None
    also: list[Listed]
    has: str | None
    ours: bool


def listed(conn: sqlite3.Connection, user_id: int) -> list[Listed]:
    """The calendars of your other devices, in their order; one two of them have, once a device."""
    if (mine := numbers.device(conn)) is None:
        return []
    said = one(conn, "SELECT value FROM kv WHERE user_id = ? AND key = ?", [user_id, CALENDARS_OF])
    known = json.loads(said["value"]) if said else {}
    return [Listed(int(device), *(c[name] for name in Listed._fields[1:]))
            for device in sorted(known, key=int) if int(device) != mine for c in known[device]]  # fmt: skip


def places(conn: sqlite3.Connection, user_id: int, item_id: int | None = None) -> dict[int, Place]:
    """Where each event is that another device has on a calendar, by item id; or only one's. With two that have it, it's
    the first's, and on the other's too."""
    there = {(c.device, c.id): c for c in listed(conn, user_id)}
    if not there:
        return {}
    found = rows(
        conn,
        "SELECT * FROM event_places WHERE user_id = ? AND (? IS NULL OR item_id = ?) ORDER BY device",
        [user_id, item_id, item_id],
    )
    out: dict[int, Place] = {}
    for r in found:
        on, before = there.get((r["device"], r["calendar"])), out.get(r["item_id"])
        also = [c for at in json.loads(r["also"]) if (c := there.get((r["device"], at))) is not None]
        if before is not None and before.calendar is not None:
            known = {before.calendar.id, *(c.id for c in before.also)}  # two computers can have the one calendar
            more = [c for c in ([on] if on else []) + also if c.id not in known]
            out[r["item_id"]] = before._replace(also=[*before.also, *more])
        elif on is not None or also or before is not None:
            more = before.also if before is not None else []
            out[r["item_id"]] = Place(on, r["event_id"], [*more, *also], r["has"], bool(r["ours"]))
    return out


def on_another(conn: sqlite3.Connection, user_id: int, item_id: int) -> bool:
    """Whether another of your devices has the event on a calendar this one doesn't read. What's on one it reads it
    knows itself, and better than from a device that may have been asleep since."""
    if (at := places(conn, user_id, item_id).get(item_id)) is None:
        return False
    read = {r["id"] for r in rows(conn, "SELECT json_extract(config, '$.calendar') AS id FROM sources "
                                        "WHERE user_id = ? AND enabled = 1", [user_id])}  # fmt: skip
    return any(c.id not in read for c in (at.calendar, *at.also) if c is not None)


def by_id(conn: sqlite3.Connection, user_id: int) -> dict[str, Listed]:
    """Another device's calendars by their id: the first's that has it."""
    return {c.id: c for c in reversed(listed(conn, user_id))}
