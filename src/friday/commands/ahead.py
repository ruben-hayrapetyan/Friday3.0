"""Your calendars past Friday's own weeks (11 Dec, the user: "events far into the future don't show up ... events that
i have on my calendar no matter when should show up"). Friday reads your calendars as far ahead as it plans
(`allocator_weeks`, 12) and makes their events its own: planned around, asked about in the Inbox when the calendar
isn't one you trust. Past those weeks, the calendars Friday reads are read a year ahead and shown as they are: on the
calendar, in their calendar's and category's colors, but not Friday's yet (nothing planned around them, nothing asked);
each becomes Friday's as it comes within its weeks. Kept per calendar (`calendar_ahead`), by its source's number, never
its name: Google's "Work" and the Mac's are two (23 Dec, the audit: the one switched off showed in place of the one
read). Google's are read once an hour by the sync job, the Mac's with each of the Mac app's readings."""

import sqlite3
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from friday.api.views import AheadEvent, RepeatOut, RepeatRule
from friday.commands.categories import place
from friday.commands.fields import own_color
from friday.commands.registry import Ctx
from friday.core import repeats as rules
from friday.core.calendars import hidden_calendars, is_filtered, left_out
from friday.core.db import rows
from friday.core.recurrence import days_shifted
from friday.core.time import format_utc
from friday.ingest import ics
from friday.planner.store import kv_get, kv_set

AHEAD_WEEKS = 52  # a year: what a calendar shows when you look ahead
AHEAD = "calendar_ahead"  # kv: {source id: {"at": when read, "events": [event, ...], "repeats": [repeat, ...]}}
EVERY_MIN = 60  # Google's, read again once an hour
IDS = 1_000_000_000  # an event that isn't Friday's yet, by its place in the list: never an item's id
FAR = 520  # weeks a repeat the phone doesn't draw is written out time by time: ten years
LOCAL = "%Y-%m-%dT%H:%M"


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
    return {"title": event.summary, "start": start, "end": end, "location": event.location, "free": event.free,
            "all_day": event.day is not None}  # fmt: skip


def read_ahead(events: list[dict[str, Any]], tz: str, way: ics.Reading) -> list[dict[str, Any]]:
    """A calendar's events past Friday's weeks, as Google (or the Mac app, in Google's shape) gives them."""
    return [e for e in (compact(ics.google_event(g, tz, way)) for g in events) if e is not None]


def keep(conn: sqlite3.Connection, user_id: int, source_id: int, events: list[dict[str, Any]], at: str,
         repeats: list[dict[str, Any]] | None = None, tz: str = "UTC") -> None:  # fmt: skip
    """A calendar's events ahead, as read at `at`, and its repeats past them, in place of what was kept for it: each
    repeat the phone draws kept as its parts; one it doesn't, written out time by time for ten years (`settle`)."""
    drawn, written = settle(repeats or [], tz)
    there = {str(r["id"]) for r in rows(conn, "SELECT id FROM sources WHERE user_id = ?", [user_id])}
    held = {k: v for k, v in (kv_get(conn, AHEAD, {}, user_id) or {}).items() if k in there}  # one gone goes
    held[str(source_id)] = {"at": at, "events": events + written, "repeats": drawn}
    kv_set(conn, AHEAD, held, user_id)


def settle(found: list[dict[str, Any]], tz: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The repeats the phone draws, with the parts it gets (`rules.for_phone`); and the times of those it doesn't,
    from where they're drawn for ten years, as events. Nor does it draw one kept by a clock that isn't always as far
    from yours: Tokyo's "Mondays 9am" are Sundays at 8pm or 7pm in New York (23 Dec, the audit: drawn on Mondays at
    8pm)."""
    drawn, written = [], []
    for kept in found:
        r = kept
        stop = (datetime.strptime(r["after"], LOCAL) + timedelta(weeks=FAR)).strftime(LOCAL)
        elsewhere = by_its_clock(r, tz, stop) if r.get("own") else None
        if elsewhere is not None and (rule := by_your_clock(r, tz, stop, elsewhere)):
            r, elsewhere = r | {"rule": rule}, None
        parts = rules.for_phone(r["rule"], r["start"], tz) if elsewhere is None else None
        if parts is not None:
            drawn.append(r | {"parts": parts})
            continue
        gone = set(r.get("except", []))
        if elsewhere is None:
            elsewhere = rules.times(rules.parse(r["rule"]), r["start"], tz, r["after"], stop, gone)
        for at in (at for at in elsewhere if at not in gone):
            end = (datetime.strptime(at, LOCAL) + timedelta(minutes=r["minutes"])).strftime(LOCAL)
            written.append({k: r.get(k) for k in ("title", "location", "free", "all_day")} | {"start": at, "end": end})
    return drawn, written


def by_its_clock(r: dict[str, Any], tz: str, stop: str) -> list[str] | None:
    """A repeat's times from where it's drawn to `stop`, worked out by the clock of its own zone and said in yours;
    None when the two clocks agree all along, so its rule is as true in yours."""
    first, zone = r["own"]
    day = timedelta(days=1)  # the two zones' dates may differ by one: read a day wider, then cut in yours
    low = (datetime.strptime(r["after"], LOCAL) - day).strftime(LOCAL)
    high = (datetime.strptime(stop, LOCAL) + day).strftime(LOCAL)
    own = rules.times(rules.parse(r["rule"]), first, zone, low, high)
    yours = [
        datetime.strptime(at, LOCAL).replace(tzinfo=ZoneInfo(zone)).astimezone(ZoneInfo(tz)).strftime(LOCAL)
        for at in own
    ]
    return None if own == yours else [at for at in yours if r["after"] <= at < stop]


def by_your_clock(r: dict[str, Any], tz: str, stop: str, times: list[str]) -> str | None:
    """The rule as your clock has it, when it gives exactly these times: New York's "Tuesdays 12:30am" are Mondays at
    11:30pm in Chicago all year (24 Dec, the audit: away from home, every repeat went to the phone as ten years of
    events). None when the two clocks don't stay as far apart, or the days can't be said that way."""
    first, _ = r["own"]
    days = datetime.strptime(r["start"], LOCAL).date() - datetime.strptime(first, LOCAL).date()
    rule = days_shifted(r["rule"], days)
    return rule if rules.times(rules.parse(rule), r["start"], tz, r["after"], stop) == times else None


def own_clock(when: dict[str, Any], tz: str) -> list[str] | None:
    """A repeat's first time by its own zone's clock, and that zone, when its calendar names another than yours."""
    zone = when.get("timeZone")
    if not zone or zone == tz or not when.get("dateTime"):
        return None
    try:
        first = local_of(when, zone)
    except (KeyError, ValueError):  # a zone this computer doesn't know: by your clock, as before
        return None
    return [first, zone] if first else None


def repeat_of(
    shape: dict[str, Any], rule: str, gone: list[str], after: str, own: list[str] | None = None
) -> dict[str, Any]:
    """A repeat as it's kept: its first time and length (from one time of it, `shape`), its rule, the times taken
    out of it, where it's drawn from, and its first time by its own zone's clock (`own_clock`)."""
    minutes = (datetime.strptime(shape["end"], LOCAL) - datetime.strptime(shape["start"], LOCAL)) // timedelta(
        minutes=1
    )
    return {"title": shape["title"], "start": shape["start"], "minutes": max(1, minutes), "all_day": shape["all_day"],
            "location": shape.get("location"), "free": shape.get("free"), "rule": rule.removeprefix("RRULE:"),
            "except": sorted(gone), "after": after} | ({"own": own} if own else {})  # fmt: skip


def local_of(when: dict[str, Any] | str, tz: str, params: str = "") -> str | None:
    """A time Google or an RRULE gives, as a local time: a date as its midnight; "…Z" (UTC) and a TZID's in your
    zone."""
    if isinstance(when, dict):
        if when.get("date"):
            return f"{when['date']}T00:00"
        if not when.get("dateTime"):
            return None
        at = datetime.fromisoformat(when["dateTime"].replace("Z", "+00:00"))
        return (at.astimezone(ZoneInfo(tz)) if at.tzinfo else at).strftime(LOCAL)
    if len(when) == 8:
        return datetime.strptime(when, "%Y%m%d").strftime("%Y-%m-%dT00:00")
    if when.endswith("Z"):
        return (
            datetime.strptime(when, "%Y%m%dT%H%M%SZ")
            .replace(tzinfo=ZoneInfo("UTC"))
            .astimezone(ZoneInfo(tz))
            .strftime(LOCAL)
        )
    zone = next((p.split("=", 1)[1] for p in params.split(";") if p.upper().startswith("TZID=")), None)
    at = datetime.strptime(when, "%Y%m%dT%H%M%S")
    return (at.replace(tzinfo=ZoneInfo(zone)).astimezone(ZoneInfo(tz)) if zone else at).strftime(LOCAL)


def exdates(recurrence: list[str], tz: str) -> list[str]:
    """The times an EXDATE takes out of a repeat ("EXDATE;TZID=America/New_York:20271104T190000"), local."""
    out = []
    for line in recurrence:
        if line.upper().startswith("EXDATE"):
            head, _, values = line.partition(":")
            out += [at for at in (local_of(v.strip(), tz, head) for v in values.split(",") if v.strip()) if at]
    return out


def from_google(items: list[dict[str, Any]], tz: str, way: ics.Reading, after: str) -> tuple[list[dict], list[dict]]:
    """A Google calendar past `after`, as it keeps it (`gcal.series`): its one-offs and moved times as events, its
    repeats as rules with the times taken out of them (cancelled, moved, or EXDATE)."""
    gone: dict[str, set[str]] = {}
    singles, masters = [], []
    for g in items:
        parent = g.get("recurringEventId")
        if parent:  # a time of a repeat moved or taken out: not where its rule puts it
            original = local_of(g.get("originalStartTime") or {}, tz)
            if original:
                gone.setdefault(parent, set()).add(original)
            if g.get("status") != "cancelled":
                singles.append(g)
        elif g.get("status") != "cancelled":
            (masters if g.get("recurrence") else singles).append(g)
    events = [e for e in read_ahead(singles, tz, way) if e["start"] >= after]
    found = []
    for m in masters:
        rule = next((r for r in m["recurrence"] if r.upper().startswith("RRULE:")), None)
        shape = compact(ics.google_event(m, tz, way))
        if rule and shape:
            out = sorted(gone.get(m.get("id", ""), set()) | set(exdates(m["recurrence"], tz)))
            found.append(repeat_of(shape, rule, out, after, own_clock(m.get("start") or {}, tz)))
    return events, found


def from_mac(posted: list[dict[str, Any]], tz: str, way: ics.Reading, after: str) -> list[dict[str, Any]]:
    """The Mac's repeats past `after`, from the times the Mac app posted (Google's shape): each once, from its
    first time (the app's `series_start`, else the earliest posted) with its rule as Calendar keeps it."""
    by_series: dict[str, list[dict[str, Any]]] = {}
    for g in posted:
        if g.get("recurringEventId") and g.get("recurrence"):
            by_series.setdefault(g["recurringEventId"], []).append(g)
    found = []
    for times in by_series.values():
        shapes = sorted(
            (s for s in (compact(ics.google_event(g, tz, way)) for g in times) if s), key=lambda s: s["start"]
        )
        if not shapes:
            continue
        rule = times[0]["recurrence"]
        rule = rule if isinstance(rule, str) else next((r for r in rule if r.upper().startswith("RRULE:")), "")
        first = local_of(times[0]["seriesStart"], tz) if times[0].get("seriesStart") else None
        shape = shapes[0] | ({"start": first, "end": (datetime.strptime(first, LOCAL) + (
            datetime.strptime(shapes[0]["end"], LOCAL) - datetime.strptime(shapes[0]["start"], LOCAL))).strftime(LOCAL)}
            if first else {})  # fmt: skip
        if rule:
            began = times[0].get("seriesStart") or min((g["start"] for g in times), key=str)
            own = own_clock(began | {"timeZone": times[0]["start"].get("timeZone")}, tz)
            found.append(repeat_of(shape, rule, [], after, own))
    return found


def read_at(conn: sqlite3.Connection, user_id: int, source_id: int) -> str | None:
    """When a calendar's events ahead were last read (UTC), if ever."""
    return ((kv_get(conn, AHEAD, {}, user_id) or {}).get(str(source_id)) or {}).get("at")


def held_for(ctx: Ctx) -> list[tuple[str, dict[str, Any]]]:
    """What's kept ahead of each calendar Friday reads now, with its name, by name."""
    held = kv_get(ctx.conn, AHEAD, {}, ctx.user_id) or {}
    reading = rows(
        ctx.conn,
        "SELECT id, name FROM sources WHERE user_id = ? AND enabled = 1 AND kind IN ('gcal', 'mac') ORDER BY name, id",
        [ctx.user_id],
    )
    return [(r["name"], held[str(r["id"])]) for r in reading if str(r["id"]) in held]


def ahead_events(ctx: Ctx, after: str) -> list[AheadEvent]:
    """The events ahead of the calendars Friday reads that start at `after` (local) or later, as the phone draws an
    event: its calendar's color (yours, else its own), its category's, the filter's say, a hidden calendar's name;
    one on two calendars once."""
    categories, busy = ctx.settings["categories"], ctx.settings["busy"]
    hidden, chosen = hidden_calendars(ctx.settings["calendar_look"]), ctx.settings["calendar_look"].colors
    found: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for calendar, kept in held_for(ctx):
        for e in kept.get("events", []):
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


def ahead_repeats(ctx: Ctx) -> list[RepeatOut]:
    """The repeats of the calendars Friday reads, as the phone draws them: in their calendar's and category's colors,
    the filter's say, a hidden calendar's name, as the events ahead (`ahead_events`); one on two calendars once."""
    categories, busy = ctx.settings["categories"], ctx.settings["busy"]
    hidden, chosen = hidden_calendars(ctx.settings["calendar_look"]), ctx.settings["calendar_look"].colors
    out, seen = [], set()
    for calendar, kept in held_for(ctx):
        for r in kept.get("repeats", []):
            key = (r["title"], r["start"], r["rule"])
            if key in seen:
                continue
            seen.add(key)
            category = place(ctx, None, r["title"], calendar, r.get("location")).category
            out.append(RepeatOut(
                title=r["title"], start=r["start"], minutes=r["minutes"], all_day=r["all_day"],
                location=r.get("location"),
                gone=r.get("except", []), after=r["after"], rule=RepeatRule(**r["parts"]), calendar=calendar,
                calendar_color=chosen.get(calendar) or own_color(ctx, calendar),
                category=category.name if category else None, category_color=category.color if category else None,
                filtered=is_filtered(r["title"], categories), hidden_calendar=calendar if calendar in hidden else None,
                left_out=left_out(r["title"], calendar, bool(r.get("free")), categories, busy),
            ))  # fmt: skip
    return out


def due(conn: sqlite3.Connection, user_id: int, source_id: int, now_utc: int) -> bool:
    """Whether a Google calendar's events ahead are to be read again: never read, or not this hour."""
    at = read_at(conn, user_id, source_id)
    return at is None or at <= format_utc(now_utc - EVERY_MIN)
