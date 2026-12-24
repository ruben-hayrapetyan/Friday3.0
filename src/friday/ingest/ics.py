"""Calendar feeds (DESIGN §22.2): an ICS text into proposed `add` inputs, by fixed rules (no LLM).

Feeds and Google Calendar share `classify`: an event of no length, or whose summary says it is due, is an
assignment due then (so is a `VTODO` with a `DUE`); an exam is an Exam with prep due before it; a timed event
that looks like a lesson is a class, and any other an event (with an `RRULE`, a series). A calendar can name
one kind for all its events instead. Times come out as local wall time in your timezone.
"""

import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from functools import cache
from typing import Any
from zoneinfo import ZoneInfo, available_timezones

import httpx
from icalendar import Calendar

from friday.core.guess import HANDED_IN
from friday.core.recurrence import local_rule
from friday.core.time import UNIT_MIN
from friday.estimate.instructions import work_in


@dataclass
class Proposed:
    command: str  # a registry command, almost always "add"
    input: dict[str, Any]
    quotes: dict[str, str] = field(default_factory=dict)  # field → the source text it came from
    confidence: float = 1.0
    fixed: bool = False  # a fixed event: a trusted source's go straight in
    series: str | None = None  # the repeating event it is one instance of


@dataclass(frozen=True)
class Event:
    """What a calendar says of one event, for reading it again another way (the small model's kind and title)."""

    summary: str
    start: str | None  # local, for a timed event
    end: str | None
    day: str | None  # for an all-day one, to `day_end` (exclusive)
    day_end: str | None
    every: str | None = None
    series: str | None = None
    location: str | None = None  # where it is: a fixed event made of it is there (27 Oct)
    alert_min: int | None = None  # its alert as the calendar has it, minutes before it starts; None, none (21 Dec)
    free: bool = (
        False  # marked free in its calendar: kept however it's read again (audit, 8 Nov: the AI's sort lost it)
    )
    zone: str | None = None  # a repeat made in another time zone than yours: its rule is on that zone's clock


def placed(proposals: list[Proposed], e: Event) -> list[Proposed]:
    """The event's place on what it makes that has a time: the calendar's say, so a place taken off there goes here."""
    for p in proposals:
        p.series = e.series
        if p.fixed:
            p.input["location"] = e.location
            p.input["alert_min"] = e.alert_min  # its calendar's, none said: Friday doesn't give it its own 10 minutes
            if e.free:  # not busy unless you count free events
                p.input["free"] = True
        if e.zone and "every" in p.input:
            p.input["zone"] = e.zone
    return proposals


@dataclass
class Found:
    external_id: str
    content_hash: str
    title: str
    text: str
    proposals: list[Proposed]
    event: Event | None = None
    read: "Reading | None" = None
    # How much work a link's event says it is, from its description, which isn't kept (24 Dec, change 7): {} where it
    # doesn't say; None: not a link's. It's a to-do's length when that's what is made of it (commands/sizes.py)
    size: dict[str, float] | None = None

    def as_kind(self, kind: str, title: str) -> list[Proposed]:
        """Its proposals were it `kind`, titled `title` (the rules' reading otherwise)."""
        if self.event is None or self.read is None:
            return self.proposals
        e = self.event
        proposals = classify(
            e.summary, e.start, e.end, e.day, e.day_end, replace(self.read, kind=kind), e.every, title=title
        )
        return placed(proposals, e)


def fetch(url: str) -> str:
    response = httpx.get(url, timeout=30, follow_redirects=True)
    response.raise_for_status()
    return response.text


def local(value: Any, tz: str) -> str | None:
    """A DTSTART or DUE as local `YYYY-MM-DDTHH:MM`; None for an all-day date."""
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is not None:
        value = value.astimezone(ZoneInfo(tz))
    return value.strftime("%Y-%m-%dT%H:%M")


@dataclass(frozen=True)
class Reading:
    """How a calendar's events are read: `kind` (a kind's name) decides for every event when set; otherwise the
    patterns do, and what matches none is an event."""

    due: re.Pattern
    exam: re.Pattern
    lesson: re.Pattern
    kind: str | None = None
    fixed_kinds: frozenset[str] = frozenset({"Class", "Exam", "Meeting", "Appointment", "Event"})
    all_day: bool = False  # all-day events that aren't due or an exam go in, without blocking time


def reading(due: str, exam: str, lesson: str, **rest: Any) -> Reading:
    return Reading(*(re.compile(p, re.IGNORECASE) for p in (due, exam, lesson)), **rest)


# What a server may write anew at each download, the event the same (23 Dec, the audit: with the time of the download
# in it, Google's private link and Moodle's had every event changed at every reading, and all of it was asked again).
STAMPS = re.compile(r"^(?:DTSTAMP|LAST-MODIFIED|CREATED|SEQUENCE)[:;].*\n?", re.IGNORECASE | re.MULTILINE)


def content_hash(raw: str, moved: Iterable[date] = ()) -> str:
    """What tells whether a feed's event has changed: its text, less the stamps of its last download; and for a repeat
    the times that are an event of their own now, or off (24 Dec, the audit: one moved after Friday first read it left
    the repeat's own text as it was, and its old time stayed on the calendar)."""
    unfolded = re.sub(r"\r?\n[ \t]", "", raw).replace("\r\n", "\n")
    left = "".join(f"\n{at}" for at in sorted(at.isoformat() for at in moved))
    return hashlib.sha256((STAMPS.sub("", unfolded) + left).encode()).hexdigest()


SITTING = re.compile(r"\b(?:quiz(?:zes)?|exams?|midterms?|prelims?|tests?)\b", re.IGNORECASE)
TOLD_IN = ("DESCRIPTION", "X-ALT-DESC")  # an event's text, plain and as a web page


def size_said(component: Any, title: str) -> dict[str, float]:
    """How much work an assignment's description says it is: its web page's part where it has one (Canvas's), as what's
    struck out there is plain in its text. A repeat's says nothing of each of its times."""
    page, text = (str(component.get(name) or "") for name in reversed(TOLD_IN))
    return work_in(page or text, title, quiz=bool(SITTING.search(title))) if component.get("RRULE") is None else {}


def without_description(component: Any) -> str:
    """An event's lines as they're kept: all but its description, which only its size is read from (24 Dec, change 7: an
    assignment's instructions aren't kept)."""
    for name in TOLD_IN:
        component.pop(name, None)
    return component.to_ical().decode("utf-8", "replace")


def told(text: str) -> int:
    """How many descriptions an event's lines hold, an alarm's own among them."""
    return sum(text.count(name) for name in TOLD_IN)


def parse_feed(text: str, tz: str, read: Reading) -> list[Found]:
    calendar = Calendar.from_ical(text)
    # One time of a repeat moved (or changed) comes as its own VEVENT, the repeat's UID and the time it replaces as
    # its RECURRENCE-ID: the repeat skips that time, as it does an EXDATE, or it showed twice
    moved: dict[str, list[date]] = {}
    for component in calendar.walk("VEVENT"):
        recurrence = component.get("RECURRENCE-ID")
        if recurrence is not None:
            moved.setdefault(str(component.get("UID", "")), []).append(recurrence.dt)
    out = []
    for component in calendar.walk():
        if component.name not in ("VEVENT", "VTODO"):
            continue
        if str(component.get("STATUS", "")).upper() == "CANCELLED":
            continue  # it isn't on: gone from the feed, as from Google's (23 Dec, the audit: it came in as if it were)
        raw = component.to_ical().decode("utf-8", "replace")
        uid = str(component.get("UID", hashlib.sha256(raw.encode()).hexdigest()[:16]))
        recurrence = component.get("RECURRENCE-ID")
        external = f"{uid}#{recurrence.dt.isoformat()}" if recurrence is not None else uid
        facts = event(component, tz, moved.get(uid, ())) if component.name == "VEVENT" else None
        proposals = from_facts(facts, read) if facts else todo(component, tz) if component.name == "VTODO" else []
        summary = str(component.get("SUMMARY", "")).strip()
        elsewhere = moved.get(uid, ()) if component.get("RRULE") is not None else ()
        size, kept = size_said(component, summary), without_description(component)
        out.append(Found(external, content_hash(raw, elsewhere), summary, kept, proposals, facts, read, size))
    return out


def event(component: Any, tz: str, moved: Iterable[date] = ()) -> Event | None:
    summary = str(component.get("SUMMARY", "")).strip()
    start_raw = component.get("DTSTART")
    if not summary or start_raw is None:
        return None
    start = local(start_raw.dt, tz)
    end_raw = component.get("DTEND")
    duration = component.get("DURATION")
    end_dt = end_raw.dt if end_raw is not None else start_raw.dt + (duration.dt if duration else timedelta(0))
    where = str(component.get("LOCATION", "")).strip() or None
    zone = zone_of(start_raw.dt, tz)
    every = repeats(component, start_raw.dt, zone or tz, moved)
    said: dict[str, Any] = {
        "every": every,
        "location": where,
        "alert_min": alarm_minutes(component, start_raw.dt, tz),
        "free": str(component.get("TRANSP", "")).upper() == "TRANSPARENT",
        "zone": zone if every else None,
    }
    if start is None:
        if not isinstance(end_dt, datetime) and end_dt <= start_raw.dt:  # no end: the day (RFC 5545), not no time
            end_dt = start_raw.dt + timedelta(days=1)
        return Event(summary, None, None, start_raw.dt.isoformat(), end_dt.isoformat(), **said)
    return Event(summary, start, local(end_dt, tz), None, None, **said)


@cache
def zone_names() -> frozenset[str]:
    """Every time zone's name: listed from the computer's files, so once (24 Dec, the audit: for every event of a link,
    a big one took half a minute of the other jobs' time)."""
    return frozenset(available_timezones())


def zone_of(start: date, tz: str) -> str | None:
    """The time zone an event was made in, when that's another than yours: a repeat is on its clock (23 Dec, the audit:
    a call at 9am every Wednesday in Tokyo, Tuesday evening in New York, came every Wednesday evening)."""
    zone = getattr(start, "tzinfo", None)
    name = getattr(zone, "key", None) or getattr(zone, "zone", None) or (str(zone) if zone is not None else None)
    return name if name is not None and name != tz and name in zone_names() else None


def alarm_minutes(component: Any, start: Any, tz: str) -> int | None:
    """An event's alert, its alarm nearest it, minutes before it starts (21 Dec, as the Mac's and Google's): a TRIGGER
    before its start ("-PT15M"), at it, or at a moment (VALUE=DATE-TIME); an all-day one's counts from its midnight in
    your zone, below 0 on the day itself (-540: 9am; 24 Dec, the audit: it read "On the day at 12am"). None: no
    alarm."""
    whole_day = not isinstance(start, datetime)
    found = []
    for alarm in component.walk("VALARM"):
        trigger = alarm.get("TRIGGER")
        at = getattr(trigger, "dt", None)
        if isinstance(at, timedelta):
            before = -at
        elif isinstance(at, datetime):
            begins = datetime.combine(start, datetime.min.time()) if whole_day else start
            zone = begins.tzinfo or ZoneInfo(tz)  # one with none is on your clock
            before = begins.replace(tzinfo=zone) - (at if at.tzinfo else at.replace(tzinfo=zone))
        else:
            continue
        found.append(max(1 - 24 * 60 if whole_day else 0, int(before.total_seconds() // 60)))
    return min(found, default=None)


def repeats(component: Any, start: date, zone: str, moved: Iterable[date] = ()) -> str | None:
    """How an event repeats, as Friday takes it (`rrule:…`), its times on `zone`'s clock: its rule, its end there, and
    the times it leaves out (EXDATE, one property or several) or has `moved` to an event of their own."""
    rule = component.get("RRULE")
    if rule is None:
        return None

    whole_day = not isinstance(start, datetime)
    text = rule.to_ical().decode()
    if not whole_day:  # an end in UTC is another day in another zone (a whole day's is its date)
        text = local_rule(text, zone)
    clock = (local(start, zone) or "T00:00")[-5:]
    found = component.get("EXDATE")
    lists = found if isinstance(found, list) else [found] if found is not None else []
    out = [*(d.dt for lst in lists for d in lst.dts), *moved]
    # a day alone is that day's time; a time, for a whole-day event, its day
    left_out = {(None if whole_day else local(at, zone)) or f"{at.isoformat()[:10]}T{clock}" for at in out}
    if not left_out:
        return f"rrule:{text}"
    return f"rrule:{text};EXDATE=" + ",".join(re.sub("[-:]", "", at) + "00" for at in sorted(left_out))


def from_facts(e: Event, read: Reading) -> list[Proposed]:
    return placed(classify(e.summary, e.start, e.end, e.day, e.day_end, read, e.every), e)


def classify(
    summary: str,
    start: str | None,
    end: str | None,
    day: str | None,
    day_end: str | None,
    read: Reading,
    every: str | None = None,
    title: str | None = None,
) -> list[Proposed]:
    """One event as proposals, timed (`start`, `end` local) or all-day (`day` to `day_end`, exclusive): something
    due, an exam with its prep, a class, or an event. `title` is the small model's tidier one."""
    quotes = {"title": summary}  # the summary is the only words worth showing
    due_at, plain = end if start else f"{day}T23:59", title or without_due(summary, read.due)
    named = title or summary
    again = {"every": every} if every else {}
    if read.kind is not None and read.kind not in read.fixed_kinds:
        return [Proposed("add", {"title": plain, "preset": read.kind, "due": due_at} | again, quotes)]
    if read.kind is None and ((start is not None and start == end) or read.due.search(summary)):
        return [Proposed("add", {"title": plain, "preset": "Assignment", "due": due_at} | again, quotes)]
    exam = read.kind == "Exam" or (read.kind is None and read.exam.search(summary) is not None)
    if start is None and read.kind is None and not exam and HANDED_IN.search(summary):
        # All day and reading like work handed in ("Assignment 4", "HW 7"): a to-do due that day, as the AI sorts it;
        # anything else all day is a day in the strip (15 Nov: "Strip, unless it says due")
        return [Proposed("add", {"title": plain, "preset": "Assignment", "due": due_at} | again, quotes)]
    eve = f"{date.fromisoformat(day) - timedelta(days=1)}T23:59" if day else None  # an all-day exam's
    prep_fields = {"title": f"Prep: {named}", "preset": "Exam prep", "due": start or eve}
    prep = [Proposed("add", prep_fields, quotes)]
    if start is None:
        if not read.all_day:
            return prep if exam else []
        fixed = {"title": named, "preset": read.kind or ("Exam" if exam else "Event"), "start": f"{day}T00:00"}
        fixed |= {"end": f"{day_end}T00:00", "blocks_time": False} | again
        return [Proposed("add", fixed, quotes, fixed=True), *(prep if exam else [])]
    kind = read.kind or ("Exam" if exam else "Class" if read.lesson.search(summary) else "Event")
    if end is None or end <= start:
        # a moment marked on a calendar read as events (no length, or an end before its start): Friday's smallest
        # block, not refused (11 Nov: one in a Family calendar was, "end_utc: must be after the start"); a calendar
        # read by the rules takes a moment as something due, above
        end = (datetime.strptime(start, "%Y-%m-%dT%H:%M") + timedelta(minutes=UNIT_MIN)).strftime("%Y-%m-%dT%H:%M")
    fields: dict[str, Any] = {"title": named, "preset": kind, "start": start, "end": end}
    if days := whole_days(start, end):
        # A birthday the Mac gives as 12:00 AM to 11:59 PM (3 Nov: "don't make full day events actually look like they
        # take the full day"): a whole-day event, at the top of its day and not busy, kept as it came in before.
        fields |= {"start": f"{days[0]}T00:00", "end": f"{days[1]}T00:00", "blocks_time": False}
    return [Proposed("add", fields | again, quotes, fixed=True), *(prep if exam else [])]


# When something is due, as a name's last words say it: "today", "by Friday", "on Oct 23 at 5pm", "11:59pm"
DAY = r"(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?"
MONTH = r"(?:jan|feb|mar|apr|may|june?|july?|aug|sept?|oct|nov|dec)[a-z]*"
AT = rf"(?:today|tonight|tomorrow|noon|midnight|(?:this|next)\s+(?:week|{DAY})|{DAY}|{MONTH}\s+\d|\d|class\b)"
WHEN_DUE = re.compile(rf"(?:(?:by|on|at|before|in)\s+(?:the\s+(?:start|end|beginning)\s+of\s+)?)?{AT}.*", re.IGNORECASE)
BEFORE_DUE = re.compile(r"(?:\s+(?:is|are|was|were))?[\s:([–—-]*$", re.IGNORECASE)


def without_due(summary: str, due: re.Pattern) -> str:
    """What's due, named without saying so: "Lab report 3 is due", "Essay is due today", "Due: Problem set 2" (24 Dec,
    the audit: only the word went, and every Moodle assignment came in as "Lab report 3 is"). Said in the middle, with
    more after it, it's part of the name."""
    for said in due.finditer(summary):
        its = said[0].rstrip(" :–—-)]")  # the words alone: a pattern of yours may take the colon too
        before, after = summary[: said.start()], summary[said.start() + len(its) :]
        if not before.strip(" ([") and re.match(r"\s*[:–—-]", after):
            return after.strip(" :–—-)]") or summary
        if not (rest := after.strip(" .!:)]–—-")) or WHEN_DUE.fullmatch(rest):
            return BEFORE_DUE.sub("", before).strip() or summary
    return summary


def whole_days(start: str, end: str | None) -> tuple[str, str] | None:
    """The days (the last exclusive) a timed event fills from midnight to 11:59 PM or the next midnight; None when it
    doesn't."""
    if end is None or start[11:] != "00:00" or end[11:] not in ("23:59", "00:00"):
        return None
    last = date.fromisoformat(end[:10]) + timedelta(days=1 if end[11:] == "23:59" else 0)
    return (start[:10], last.isoformat()) if last.isoformat() > start[:10] else None


def todo(component: Any, tz: str) -> list[Proposed]:
    summary = str(component.get("SUMMARY", "")).strip()
    due_raw = component.get("DUE")
    if not summary or due_raw is None:
        return []
    due = local(due_raw.dt, tz) or f"{due_raw.dt.isoformat()}T23:59"  # a date alone is due at day's end
    return [Proposed("add", {"title": summary, "preset": "Assignment", "due": due}, {"title": summary})]


def beside(event: dict[str, Any], rule: Any = None) -> dict[str, Any]:
    """What's kept with a calendar's event and never compared: its repeat's `recurrence`, and what it `has` that only
    its own service can hold, counted: guests (not you, nor a room), attachments, a video call (24 Dec, the user's
    answer: moved to another service's calendar, they stay behind, and the Calendar menu says so)."""
    guests = sum(not (a.get("self") or a.get("resource")) for a in event.get("attendees") or [])
    ways_in = (event.get("conferenceData") or {}).get("entryPoints") or []
    call = bool(event.get("hangoutLink")) or any(w.get("entryPointType") == "video" for w in ways_in)
    counted = {"guests": guests, "files": len(event.get("attachments") or []), "call": call}
    has = {k: v for k, v in counted.items() if v}
    return ({"recurrence": rule} if rule else {}) | ({"has": has} if has else {})


def google_event(
    event: dict[str, Any], tz: str, read: Reading, rule: str | None = None, default_alert: int | None = None
) -> Found | None:
    """A Google Calendar event (one instance, `singleEvents`); None for one you declined. Instances of a repeating
    event share its id as `series`, and its `rule` is kept with them. Kept even when the rules propose nothing, for
    the small model to read. Its alert: its own pop-up reminder (the one nearest it), else its calendar's
    `default_alert` unless it says it has none (21 Dec); kept out of what's compared, so a changed alert is kept
    quietly (suggesting.keep_alerts), never asked about."""
    if any(a.get("self") and a.get("responseStatus") == "declined" for a in event.get("attendees", [])):
        return None
    summary = (event.get("summary") or "").strip() or "Busy"
    start, end = event.get("start", {}), event.get("end", {})
    series = event.get("recurringEventId")
    # Where it is: in the text only when it has one, so events without a place read before aren't "changed" (27 Oct).
    location = (event.get("location") or "").strip()
    where = {"location": location} if location else {}
    if event.get("transparency") == "transparent":  # free or busy is a change too (audit, 8 Nov)
        where |= {"free": True}
    reminders = event.get("reminders") or {}
    popups = [r["minutes"] for r in reminders.get("overrides") or []
              if r.get("method", "popup") == "popup" and isinstance(r.get("minutes"), int)]  # fmt: skip
    alert = min(popups) if popups else default_alert if reminders.get("useDefault", True) else None
    said: dict[str, Any] = {
        "series": series,
        "location": location or None,
        "alert_min": alert,
        "free": "free" in where,
    }
    if "dateTime" in start:
        timed = local(datetime.fromisoformat(start["dateTime"]), tz), local(datetime.fromisoformat(end["dateTime"]), tz)
        facts = Event(summary, *timed, None, None, **said)
    else:
        facts = Event(summary, None, None, start.get("date"), end.get("date"), **said)
    text = json.dumps({"summary": summary, "start": start, "end": end} | where, sort_keys=True)
    digest = hashlib.sha256(text.encode()).hexdigest()  # without the rule, so instances read before aren't "changed"
    kept = beside(event, rule)
    if kept:
        text = json.dumps({"summary": summary, "start": start, "end": end} | where | kept, sort_keys=True)
    return Found(event["id"], digest, summary, text, from_facts(facts, read), facts, read)
