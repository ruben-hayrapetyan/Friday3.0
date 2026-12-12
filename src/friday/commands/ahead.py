"""Your calendars past Friday's own weeks (11 Dec, the user: "events far into the future don't show up ... events that
i have on my calendar no matter when should show up"). Friday reads your calendars as far ahead as it plans
(`allocator_weeks`, 12) and makes their events its own: planned around, asked about in the Inbox when the calendar
isn't one you trust. Past those weeks, the calendars Friday reads are read a year ahead and shown as they are: on the
calendar, in their calendar's and category's colors, but not Friday's yet (nothing planned around them, nothing asked);
each becomes Friday's as it comes within its weeks. Kept per calendar (`calendar_ahead`): Google's read once an hour by
the sync job, the Mac's with each of the Mac app's readings."""

import sqlite3
from typing import Any

from friday.api.views import AheadEvent
from friday.commands.categories import place
from friday.commands.fields import own_color
from friday.commands.registry import Ctx
from friday.core.calendars import hidden_calendars, is_filtered, left_out
from friday.core.db import rows
from friday.core.time import format_utc
from friday.ingest import ics
from friday.planner.store import kv_get, kv_set

AHEAD_WEEKS = 52  # a year: what a calendar shows when you look ahead
AHEAD = "calendar_ahead"  # kv: {calendar: {"at": when read, "events": [event, ...]}}
EVERY_MIN = 60  # Google's, read again once an hour
IDS = 1_000_000_000  # an event that isn't Friday's yet, by its place in the list: never an item's id


def window_end(settings: dict, now_utc: int) -> int:
    """Where Friday's own weeks end, UTC minutes: the calendars are read to here and their events made Friday's."""
    return now_utc + settings["time"].allocator_weeks * 7 * 1440


def compact(found: ics.Found | None) -> dict[str, Any] | None:
    """An event as it's kept ahead: its title, local start and end (an all-day one midnight to midnight), where it
    is, and whether its calendar marks it free; None for one declined, or with no time."""
    event = found.event if found is not None else None
    if event is None:
        return None
    if event.start and event.end:
        start, end = event.start[:16], event.end[:16]
    elif event.day and event.day_end:
        start, end = f"{event.day}T00:00", f"{event.day_end}T00:00"
    else:
        return None
    return {"title": event.summary, "start": start, "end": end, "location": event.location, "free": event.free}


def read_ahead(events: list[dict[str, Any]], tz: str, way: ics.Reading) -> list[dict[str, Any]]:
    """A calendar's events past Friday's weeks, as Google (or the Mac app, in Google's shape) gives them."""
    return [e for e in (compact(ics.google_event(g, tz, way)) for g in events) if e is not None]


def keep(conn: sqlite3.Connection, user_id: int, calendar: str, events: list[dict[str, Any]], at: str) -> None:
    """A calendar's events ahead, as read at `at`, in place of what was kept for it."""
    held = kv_get(conn, AHEAD, {}, user_id) or {}
    held[calendar] = {"at": at, "events": events}
    kv_set(conn, AHEAD, held, user_id)


def read_at(conn: sqlite3.Connection, user_id: int, calendar: str) -> str | None:
    """When a calendar's events ahead were last read (UTC), if ever."""
    return ((kv_get(conn, AHEAD, {}, user_id) or {}).get(calendar) or {}).get("at")


def ahead_events(ctx: Ctx, after: str) -> list[AheadEvent]:
    """The events ahead of the calendars Friday reads that start at `after` (local) or later, as the phone draws an
    event: its calendar's color (yours, else its own), its category's, the filter's say, a hidden calendar's name;
    one on two calendars once."""
    reading = {r["name"] for r in rows(ctx.conn, "SELECT name FROM sources WHERE user_id = ? AND enabled = 1 "
                                                 "AND kind IN ('gcal', 'mac')", [ctx.user_id])}  # fmt: skip
    held = kv_get(ctx.conn, AHEAD, {}, ctx.user_id) or {}
    categories, busy = ctx.settings["categories"], ctx.settings["busy"]
    hidden, chosen = hidden_calendars(ctx.settings["calendar_look"]), ctx.settings["calendar_look"].colors
    found: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for calendar in sorted(held):
        if calendar not in reading:
            continue
        for e in held[calendar].get("events", []):
            key = (e["title"], e["start"], e["end"])
            if e["start"] < after or key in seen:
                continue
            seen.add(key)
            found.append(e | {"calendar": calendar})
    out = []
    for e in sorted(found, key=lambda e: (e["start"], e["title"])):
        calendar, title = e["calendar"], e["title"]
        category = place(ctx, None, title, calendar, e.get("location")).category
        out.append(AheadEvent(
            id=IDS + len(out), title=title, start=e["start"], end=e["end"], location=e.get("location"),
            calendar=calendar, calendar_color=chosen.get(calendar) or own_color(ctx, calendar),
            category=category.name if category else None, category_color=category.color if category else None,
            filtered=is_filtered(title, categories), hidden_calendar=calendar if calendar in hidden else None,
            left_out=left_out(title, calendar, bool(e.get("free")), categories, busy),
        ))  # fmt: skip
    return out


def due(conn: sqlite3.Connection, user_id: int, calendar: str, now_utc: int) -> bool:
    """Whether a Google calendar's events ahead are to be read again: never read, or not this hour."""
    at = read_at(conn, user_id, calendar)
    return at is None or at <= format_utc(now_utc - EVERY_MIN)
