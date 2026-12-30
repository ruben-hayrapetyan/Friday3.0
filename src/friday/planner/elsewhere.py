"""The calendars your other devices have, and what's on them (25 Dec, change 1). A phone's page can't see your Google
calendars, nor a second computer the first one's Mac calendars: the device that can says which calendar each event is
on (`event_places`) and what calendars there are (kv `calendars_of`), and every other one shows it, plans by it, and
queues what you change for that device to send (commands/places.py). What waits in the Inbox goes the same way
(`ASKED`). Nothing here on a Friday of its own."""

import json
import re
import sqlite3
from typing import Any, NamedTuple

from friday.core import numbers
from friday.core.db import one, rows
from friday.core.numbers import in_order

CALENDARS_OF = "calendars_of"  # kv: each device's calendars, by its number
# kv: by device, the to-dos it brought in (commands/brought.py), by item id: {"from": "Canvas", "size": {"pages": 20}}
BROUGHT_IN = "brought_in"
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


class Off(NamedTuple):
    """An event moved off a calendar by another of your devices."""

    at: str
    took: str | None  # the event it deleted there (`event_key`); None, it's on another calendar as it was


def event_key(external_id: str) -> str:
    """An event's own id, and its occurrence's, without the calendar the Mac's copy of a Google one is under."""
    return re.sub(r"^[^:@]+:", "", external_id)


def listed(conn: sqlite3.Connection, user_id: int) -> list[Listed]:
    """The calendars of your other devices, in their order; one two of them have, once a device."""
    return [Listed(device, *(c[name] for name in Listed._fields[1:]))
            for device, theirs in told_by(conn, CALENDARS_OF, user_id) for c in theirs]  # fmt: skip


def told_by(conn: sqlite3.Connection, key: str, user_id: int) -> list[tuple[int, Any]]:
    """What each other device says of itself there, in their order; nothing on a Friday of its own."""
    if (mine := numbers.device(conn)) is None:
        return []
    said = one(conn, "SELECT value FROM kv WHERE user_id = ? AND key = ?", [user_id, key])
    known = json.loads(said["value"]) if said else {}
    return [(int(device), known[device]) for device in sorted(known, key=int) if int(device) != mine]


def taken_off(
    conn: sqlite3.Connection, user_id: int, item_id: int | None = None
) -> dict[int, dict[str, dict[int, Off]]]:
    """The calendars each event was moved off in Friday, with nothing of it put there since: the devices that did it,
    when, and which event it was there (26 Dec: the others found it gone from there, took it for cancelled, and it was
    gone from your week). Two moved at once, neither device knowing of the other's: the one from where the first had
    put it came after."""
    since = (
        "SELECT 1 FROM event_writes p WHERE p.item_id = w.item_id AND p.op IN ('save', 'move') "
        "AND (p.op = 'save' OR p.device IS w.device OR p.rule IS w.calendar_id)"
    )
    found = rows(
        conn,
        "SELECT w.item_id, w.rule, w.device, w.done_utc, w.took FROM event_writes w WHERE w.user_id = ? "
        "AND (? IS NULL OR w.item_id = ?) AND w.op = 'move' AND w.rule > '' AND w.calendar_id <> w.rule "
        f"AND w.done_utc IS NOT NULL AND NOT EXISTS ({since} AND p.calendar_id = w.rule AND p.done_utc IS NOT NULL "
        f"AND ({in_order('p')}) > ({in_order('w')})) ORDER BY {in_order('w')}",
        [user_id, item_id, item_id],
    )
    out: dict[int, dict[str, dict[int, Off]]] = {}
    for r in found:
        out.setdefault(r["item_id"], {}).setdefault(r["rule"], {})[r["device"]] = Off(r["done_utc"], r["took"])
    return out


def left_since(off: dict[str, dict[int, Off]], calendar: str | None, device: int | None, event: str | None,
               found: str | None) -> bool:  # fmt: skip
    """Whether another device took the `event` off a calendar where this one last `found` it. One it deleted there is
    gone, whenever this one read it by its own clock (26 Dec), and one made there anew isn't it; one moved on as it was
    can have been moved back in Google itself, and is found there again."""
    return any(
        by != device and (o.took == event_key(event) if o.took and event else (found or "") <= o.at)
        for by, o in off.get(calendar or "", {}).items()
    )


def places(conn: sqlite3.Connection, user_id: int, item_id: int | None = None) -> dict[int, Place]:
    """Where each event is that another device has on a calendar, by item id; or only one's. With two that have it, it's
    the first's, and on the other's too. Not where another took it off since: that device hasn't heard yet."""
    there = {(c.device, c.id): c for c in listed(conn, user_id)}
    if not there:
        return {}
    off = taken_off(conn, user_id, item_id)
    found = rows(
        conn,
        "SELECT * FROM event_places WHERE user_id = ? AND (? IS NULL OR item_id = ?) ORDER BY device",
        [user_id, item_id, item_id],
    )
    out: dict[int, Place] = {}
    for r in found:
        of = off.get(r["item_id"], {})
        gone = {c for c in of if left_since(of, c, r["device"], r["event_id"], r["found_utc"])}
        on, before = there.get((r["device"], r["calendar"])), out.get(r["item_id"])
        on = None if on is not None and on.id in gone else on
        also = [c for at in json.loads(r["also"]) if (c := there.get((r["device"], at))) is not None and at not in gone]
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


def brought_in(conn: sqlite3.Connection, user_id: int) -> dict[int, dict[str, Any]]:
    """The to-dos another device of yours brought in: where from, and the size its instructions say, if they do."""
    others = reversed(told_by(conn, BROUGHT_IN, user_id))  # of two that did, the first one's word
    return {int(item_id): of for _, theirs in others for item_id, of in theirs.items()}


def by_id(conn: sqlite3.Connection, user_id: int) -> dict[str, Listed]:
    """Another device's calendars by their id: the first's that has it."""
    return {c.id: c for c in reversed(listed(conn, user_id))}
