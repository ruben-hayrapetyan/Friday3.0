"""What Friday last knew an event's calendar to have: its title, place and alert, on the latest suggestion Friday
accepted for it. Kept by each reading of the calendar and by each save to it, so what you changed here since is what
differs: only that is sent (commands/eventwrites.py), and only what changed there is taken (suggesting.keep_alerts).
23 Dec, the last audit: kept by readings only, a change made and changed back before the next one stayed on the
calendar, and an alert set on an event just made here was put back by it.

And when it is (`times`), once its calendar says another time (24 Dec, the audit: an event moved to 4pm in Google
waited in the Inbox, and a note added here moved it back to 2pm there, for everyone invited: the time last read was
taken for the time you'd taken). A calendar's new time counts once you, or a calendar you trust, take it."""

import json
import sqlite3
from datetime import datetime
from typing import Any

from friday.core.db import rows
from friday.core.time import UNIT_MIN, parse_local, to_local, to_utc
from friday.ingest.ics import whole_days

FIELDS = ("title", "location", "alert_min")
ITS_CALENDARS = (*FIELDS, "start_utc", "end_utc")  # what an event's calendar has of it


def accepted(conn: sqlite3.Connection, item_id: int) -> list[tuple[int, str, dict[str, Any]]]:
    """The suggestions accepted for an event, the latest first: each one's id, its command and what it said."""
    found = rows(
        conn,
        "SELECT id, command, input FROM suggestions WHERE item_id = ? AND status = 'accepted' ORDER BY id DESC",
        [item_id],
    )
    return [(r["id"], r["command"], json.loads(r["input"] or "{}")) for r in found]


def set_aside(conn: sqlite3.Connection, item_id: int) -> list[tuple[str, dict[str, Any]]]:
    """What its calendar first said of an event you'd written in Friday already, set aside then as the one you had,
    once a change there was taken for it (26 Dec: that change says only what changed)."""
    found = rows(
        conn,
        "SELECT DISTINCT s.id, s.command, s.input FROM suggestions a JOIN suggestions s ON s.raw_input_id = "
        "a.raw_input_id AND s.duplicate_of = a.item_id AND s.status = 'superseded' WHERE a.item_id = ? "
        "AND a.status = 'accepted' ORDER BY s.id",
        [item_id],
    )
    return [(r["command"], json.loads(r["input"] or "{}")) for r in found]


def last_read(conn: sqlite3.Connection, item_id: int) -> dict[str, Any] | None:
    """The event's title (as Friday tidied it), place and alert as last read or saved, each from the latest that says
    it; one never kept is missing (an alert, before alerts were read). None for one Friday made and keeps itself."""
    said = [(command, read) for _, command, read in accepted(conn, item_id)]
    if not said:
        return None
    known: dict[str, Any] = {}
    for command, read in [*set_aside(conn, item_id), *reversed(said)]:
        if read.get("title"):
            known["title"] = read["title"]
        # none said, before places were read, is no place; a change that doesn't say one leaves it (24 Dec)
        if "location" in read or (command == "add" and "title" in read):
            known["location"] = read.get("location") or None
        if "alert_min" in read:
            known["alert_min"] = read["alert_min"]
    return known


def now_has(conn: sqlite3.Connection, item_id: int, fields: dict[str, Any]) -> None:
    """The calendar has these from now on: read there just now, or saved there."""
    said = accepted(conn, item_id)
    if not said or not fields:
        return
    latest, _, read = said[0]
    kept = read | (last_read(conn, item_id) or {}) | fields
    conn.execute("UPDATE suggestions SET input = ? WHERE id = ?", [json.dumps(kept), latest])


def read_times(conn: sqlite3.Connection, item_id: int, tz: str) -> tuple[int, int] | None:
    """When its calendar has the event, as last taken from it or saved to it, in UTC minutes; None when that isn't
    known. A time that waits in the Inbox, or that you turned down, isn't it."""
    parts = times_kept(conn, item_id)
    return input_times(json.dumps(parts), tz) if parts is not None else None


def times_kept(conn: sqlite3.Connection, item_id: int) -> dict[str, Any] | None:
    """The start and end last taken from the event's calendar or saved there, as the calendar gives them: as kept
    (`keep_times`), else those of the input itself, which hasn't said others since."""
    found = rows(
        conn,
        "SELECT s.input, r.content FROM suggestions s JOIN raw_inputs r ON r.id = s.raw_input_id JOIN sources src "
        "ON src.id = r.source_id WHERE s.item_id = ? AND s.status = 'accepted' AND src.kind IN ('gcal', 'mac') "
        "ORDER BY s.id DESC",
        [item_id],
    )
    for s in found:
        said = json.loads(s["input"] or "{}")
        if said.get("times"):
            return dict(said["times"])
        if "start" in said:
            break
    return times_in(found[0]["content"]) if found else None


def times_in(content: str | None) -> dict[str, Any] | None:
    """A calendar input's start and end, as the calendar gives them; None when it's no event's (a link's text)."""
    try:
        said = json.loads(content or "")
        return {"start": said["start"], "end": said["end"]} if said["start"] and said["end"] else None
    except (KeyError, TypeError, ValueError):
        return None


def keep_times(conn: sqlite3.Connection, raw_id: int) -> None:
    """The calendar is about to say something else of an input: the times you had taken from it are kept, until the
    new ones are taken too."""
    for r in rows(conn, "SELECT DISTINCT item_id FROM suggestions WHERE raw_input_id = ? AND status = 'accepted' "
                        "AND command != 'drop' AND item_id IS NOT NULL", [raw_id]):  # fmt: skip
        if (parts := times_kept(conn, r["item_id"])) is not None:
            now_has(conn, r["item_id"], {"times": parts})


def input_times(content: str | None, tz: str) -> tuple[int, int] | None:
    """When a calendar input (as Google, and the Mac app, shape an event) starts and ends, in UTC minutes, as Friday
    keeps them (`ics.classify`): 12:00 AM to 11:59 PM is the whole day, and one of no length has Friday's smallest."""
    start, end = input_moment(content, "start", tz), input_moment(content, "end", tz)
    if start is None or end is None:
        return None
    if end <= start:
        return start, start + UNIT_MIN
    days = whole_days(*(to_local(at, tz).strftime("%Y-%m-%dT%H:%M") for at in (start, end)))
    if days is None:
        return start, end
    first, last = (to_utc(parse_local(f"{day}T00:00"), tz) for day in days)
    return first, last


def input_moment(content: str | None, side: str, tz: str) -> int | None:
    """When a calendar input starts or ends (`side`); None when it doesn't say (a feed's own text, a message)."""
    try:
        at = json.loads(content or "").get(side) or {}
        if "dateTime" in at:
            return int(datetime.fromisoformat(at["dateTime"]).timestamp() // 60)
        if "date" in at:  # an all-day one starts, and ends, at the start of its `date`, there
            return to_utc(parse_local(f"{at['date']}T00:00"), tz)
    except (ValueError, TypeError, AttributeError):
        pass
    return None


def same_event(before: str | None, now: str | None) -> bool:
    """Whether two readings of a calendar's event say the same of it, however each writes its times: "2pm in New York"
    is "11am in Los Angeles", and whose clock it's in isn't a change (24 Dec, the audit: compared as text, every timed
    event counted as changed when the Mac flew, or when the Mac app began to say a repeat's time zone)."""
    was = by_moments(before)
    return was is not None and was == by_moments(now)


def by_moments(content: str | None) -> dict[str, Any] | None:
    """What a calendar's event says, its times as moments, without what's only kept with it (`ics.beside`), which isn't
    compared either; None for anything else."""
    try:
        said = dict(json.loads(content or ""))
        for side in ("start", "end"):
            at = said[side]
            if "dateTime" in at and (moment := datetime.fromisoformat(at["dateTime"])).tzinfo is not None:
                said[side] = moment.timestamp()
    except (KeyError, TypeError, ValueError):
        return None
    said.pop("recurrence", None)
    said.pop("has", None)
    return said


def what_it_has(content: str | None) -> dict[str, Any]:
    """The guests, attachments and video call of a calendar's event as last read (`ics.beside`); {} for none."""
    try:
        return dict(json.loads(content or "").get("has") or {})
    except (AttributeError, TypeError, ValueError):
        return {}


def keep_what_it_has(conn: sqlite3.Connection, seen: dict[str, Any], now: str) -> None:
    """A guest added there, or a call, isn't a change to it for you: known quietly (24 Dec)."""
    has = what_it_has(now)
    if has == what_it_has(seen["content"]):
        return
    said = {k: v for k, v in json.loads(seen["content"] or "{}").items() if k != "has"} | ({"has": has} if has else {})
    seen["content"] = json.dumps(said, sort_keys=True)
    conn.execute("UPDATE raw_inputs SET content = ? WHERE id = ?", [seen["content"], seen["id"]])
