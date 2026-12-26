"""Google Calendar (DESIGN §22.2–22.3) through the API client: read the calendars you picked, and publish the plan
one way into a "Friday" calendar that only Friday writes. Turning events into items is `ingest/ics.py`'s job;
deciding what to publish is `commands/google.py`'s."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from googleapiclient.errors import HttpError

from friday.core.time import format_utc

KEY = "friday"  # the block key, in extendedProperties.private


def rfc3339(moment: int) -> str:
    return format_utc(moment).replace("Z", ":00Z")


def paged(request: Any, **params: Any) -> list[dict[str, Any]]:
    out, token = [], None
    while True:
        page = request.list(**params, pageToken=token).execute()
        out += page.get("items", [])
        token = page.get("nextPageToken")
        if not token:
            return out


def calendars(service: Any) -> list[dict[str, Any]]:
    """Every calendar in the account: id, name, whether it is the primary one and whether you may write to it."""
    return [
        {
            "id": c["id"],
            "name": c.get("summaryOverride") or c.get("summary") or c["id"],
            "primary": bool(c.get("primary")),
            "writable": c.get("accessRole", "owner") in ("owner", "writer"),
            "color": c.get("backgroundColor"),  # its color in Google, for its events when you chose none
            "alert": default_alert(c),  # its events' alert when they don't say their own (21 Dec)
        }
        for c in paged(service.calendarList())
    ]


def reminders(alert_min: int | None) -> dict[str, Any]:
    """An event's alert as Google has it: its own pop-up reminder, or none (never the calendar's default, so it is
    the one you set)."""
    return {"useDefault": False, "overrides": [] if alert_min is None else [{"method": "popup", "minutes": alert_min}]}


MOST_REMINDERS = 5  # an event's own in Google


def beside_the_rest(service: Any, calendar_id: str, event_id: str, alert: dict[str, Any]) -> dict[str, Any]:
    """The alert Friday sends (`reminders`) with the event's other reminders, which a patch would take off: its email
    ones, and pop-ups further out than the alert, so it stays the nearest, as the Mac app keeps a Mac event's alarms
    (23 Dec, the last audit). One on its calendar's defaults has those."""
    had = service.events().get(calendarId=calendar_id, eventId=event_id).execute().get("reminders") or {}
    if had.get("useDefault", "overrides" not in had):
        found = service.calendarList().get(calendarId=calendar_id).execute().get("defaultReminders") or []
    else:
        found = had.get("overrides") or []
    set_to = [r["minutes"] for r in alert["overrides"]]
    rest = [r for r in found if r.get("method", "popup") != "popup" or (set_to and r.get("minutes", 0) > set_to[0])]
    return {"useDefault": False, "overrides": (alert["overrides"] + rest)[:MOST_REMINDERS]}


def default_alert(calendar: dict[str, Any]) -> int | None:
    """A calendar's default pop-up reminder, minutes before its events: the one nearest them; None for none."""
    popups = [r["minutes"] for r in calendar.get("defaultReminders") or []
              if r.get("method", "popup") == "popup" and isinstance(r.get("minutes"), int)]  # fmt: skip
    return min(popups) if popups else None


def save_event(service: Any, calendar_id: str, event_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """Change the fields in `body` of an event (a patch: its guests, place and the rest stay); new ones are made by
    `insert_once`."""
    if "reminders" in body:
        body = body | {"reminders": beside_the_rest(service, calendar_id, event_id, body["reminders"])}
    body = body | {side: one_form(body[side]) for side in ("start", "end") if side in body}
    return dict(service.events().patch(calendarId=calendar_id, eventId=event_id, body=body).execute())


def one_form(at: dict[str, Any]) -> dict[str, Any]:
    """A patch's start or end, with the form it had taken off: Google keeps what a patch doesn't name, and refuses a
    day and a time together (23 Dec, the audit: an event made all day here never was there)."""
    return at | ({"dateTime": None, "timeZone": None} if "date" in at else {"date": None})


def read_event(service: Any, calendar_id: str, event_id: str) -> dict[str, Any] | None:
    """An event as Google has it; None for one deleted there."""
    try:
        event = dict(service.events().get(calendarId=calendar_id, eventId=event_id).execute())
    except HttpError as error:
        if error.resp.status not in (404, 410):
            raise
        return None
    return None if event.get("status") == "cancelled" else event


def insert_once(
    service: Any, calendar_id: str, event_ids: Sequence[str], body: dict[str, Any]
) -> tuple[dict[str, Any], bool]:
    """Make an event under an id Friday chose, so trying again after Google made it but before Friday heard (the
    answer lost, Friday stopped) finds that one rather than making a second: Google refuses an id it has, or that was
    a deleted event's, and then it's the next one. And whether it was there."""
    api = service.events()
    for event_id in event_ids:
        try:
            return dict(api.insert(calendarId=calendar_id, body=body | {"id": event_id}).execute()), False
        except HttpError as error:
            if error.resp.status != 409:
                raise
            refused = error
        if (found := read_event(service, calendar_id, event_id)) is not None:
            return found, True
    raise refused


def read_one(service: Any, calendar_id: str, event_ids: Sequence[str]) -> dict[str, Any] | None:
    """The event under the first of these ids that isn't a deleted one's; None when there's none."""
    return next((e for i in event_ids if (e := read_event(service, calendar_id, i)) is not None), None)


def move_event(service: Any, calendar_id: str, event_id: str, destination: str) -> dict[str, Any]:
    """Move an event to another of your calendars, as Google Calendar's calendar menu does: the same event, its id,
    guests and the rest kept (a repeating one moves whole)."""
    return dict(service.events().move(calendarId=calendar_id, eventId=event_id, destination=destination).execute())


def delete_event(service: Any, calendar_id: str, event_id: str) -> bool:
    """Delete an event; one already gone is fine. Whether it was there."""
    try:
        service.events().delete(calendarId=calendar_id, eventId=event_id).execute()
    except HttpError as error:
        if error.resp.status not in (404, 410):
            raise
        return False
    return True


def events(service: Any, calendar_id: str, time_min: str, time_max: str | None = None) -> list[dict[str, Any]]:
    """Single instances (recurring events expanded by Google) ending after `time_min`."""
    window = {"timeMin": time_min} | ({"timeMax": time_max} if time_max else {})
    return paged(service.events(), calendarId=calendar_id, singleEvents=True, maxResults=2500, **window)


def series(service: Any, calendar_id: str, time_min: str) -> list[dict[str, Any]]:
    """Events as the calendar keeps them, ending after `time_min`, with no end to how far: a repeat once (its
    `recurrence`), a time moved or taken out of one (by its `originalStartTime`; a taken-out one `cancelled`), and
    each one-off: the calendar past what's read time by time (commands/ahead.py)."""
    return paged(service.events(), calendarId=calendar_id, singleEvents=False, showDeleted=True, maxResults=2500,
                 timeMin=time_min)  # fmt: skip


def delete_from(service: Any, calendar_id: str, event_id: str) -> bool:
    """Delete an event and, when it's one time of a repeat, every later time too: the whole repeat from its first
    time, else the repeat ended just before this one. One already gone is fine. Whether it was there."""
    try:
        event = service.events().get(calendarId=calendar_id, eventId=event_id).execute()
    except HttpError as error:
        if error.resp.status not in (404, 410):
            raise
        return False
    if event.get("status") == "cancelled":
        return False
    repeat = event.get("recurringEventId")
    if not repeat:
        return delete_event(service, calendar_id, event_id)
    first = first_instance(service, calendar_id, repeat, "1970-01-01T00:00:00Z")
    if first is None or first["id"] == event_id:
        return delete_event(service, calendar_id, repeat)
    master = service.events().get(calendarId=calendar_id, eventId=repeat).execute()
    start = event.get("originalStartTime") or event["start"]
    ended = [ended_before(r, start) if r.startswith("RRULE:") else r for r in master.get("recurrence", [])]
    service.events().patch(calendarId=calendar_id, eventId=repeat, body={"recurrence": ended}).execute()
    return True


def end_repeat(service: Any, calendar_id: str, event_id: str, end: str, tz: str) -> bool:
    """A repeating event's end set from one of its times (`end`: "UNTIL=YYYYMMDD", its times that day kept, or "" for
    never), on the repeat its times come from; its skipped and added dates stay. Says whether there was one to end."""
    try:
        event = service.events().get(calendarId=calendar_id, eventId=event_id).execute()
    except HttpError as error:
        if error.resp.status not in (404, 410):
            raise
        return False
    repeat = event.get("recurringEventId") or (event_id if event.get("recurrence") else None)
    if not repeat:
        return False
    master = event if repeat == event_id else service.events().get(calendarId=calendar_id, eventId=repeat).execute()
    day = end.removeprefix("UNTIL=")[:8]
    start = master.get("start") or event.get("originalStartTime") or event.get("start") or {}
    if not day:
        until = None
    elif "date" in start:
        until = day  # a whole-day repeat ends on a date
    else:
        zone = ZoneInfo(start.get("timeZone") or tz)
        last = datetime.strptime(day, "%Y%m%d").replace(hour=23, minute=59, second=59, tzinfo=zone)
        until = last.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    lines = []
    for line in master.get("recurrence", []):
        if line.startswith("RRULE:"):
            parts = [p for p in line.removeprefix("RRULE:").split(";") if p.split("=")[0] not in ("UNTIL", "COUNT")]
            line = "RRULE:" + ";".join([*parts, *([f"UNTIL={until}"] if until else [])])
        lines.append(line)
    service.events().patch(calendarId=calendar_id, eventId=repeat, body={"recurrence": lines}).execute()
    return True


def ended_before(rule: str, start: dict[str, str]) -> str:
    """An RRULE line ended just before `start` (Google's start: a date, or a time with its offset)."""
    if "date" in start:
        until = (date.fromisoformat(start["date"]) - timedelta(days=1)).strftime("%Y%m%d")
    else:
        moment = datetime.fromisoformat(start["dateTime"].replace("Z", "+00:00")) - timedelta(seconds=1)
        until = moment.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    parts = [p for p in rule.removeprefix("RRULE:").split(";") if p.split("=")[0] not in ("UNTIL", "COUNT")]
    return "RRULE:" + ";".join([*parts, f"UNTIL={until}"])


def first_instance(service: Any, calendar_id: str, event_id: str, time_min: str) -> dict[str, Any] | None:
    """A repeating event's first time ending after `time_min`, as Google lists its instances."""
    found = (
        service.events().instances(calendarId=calendar_id, eventId=event_id, timeMin=time_min, maxResults=1).execute()
    )
    items = found.get("items") or []
    return items[0] if items else None


def repeat_rules(service: Any, calendar_id: str, series_ids: set[str]) -> dict[str, str]:
    """Each repeating event's RRULE (like `FREQ=YEARLY`), from the event its instances come from; instances alone
    can't tell a yearly birthday from a weekly lecture. One that can't be read is left out."""
    out = {}
    for series_id in sorted(series_ids):
        try:
            master = service.events().get(calendarId=calendar_id, eventId=series_id).execute()
        except HttpError:
            continue
        found = [r.removeprefix("RRULE:") for r in master.get("recurrence", []) if r.startswith("RRULE:")]
        if found:
            out[series_id] = found[0]
    return out


@dataclass
class Block:
    key: str
    title: str
    start: str  # RFC 3339
    end: str
    tentative: bool
    link: str | None = None  # the event's description
    all_day: bool = False  # a break (19 Nov): `start` and `end` are dates, the end the day after the last


def has_calendar(service: Any, calendar_id: str) -> bool:
    """Whether a calendar is there still: you may have deleted it in Google."""
    try:
        service.calendars().get(calendarId=calendar_id).execute()
    except HttpError as error:
        if error.resp.status not in (404, 410):
            raise
        return False
    return True


def own_calendar(service: Any, tz: str) -> str:
    """A "Friday" calendar, made for the plan."""
    return str(service.calendars().insert(body={"summary": "Friday", "timeZone": tz}).execute()["id"])


def empty(service: Any, calendar_id: str, time_min: str) -> None:
    """The plan taken off a calendar of Friday's, from `time_min` on; one you've deleted has none."""
    if has_calendar(service, calendar_id):
        publish(service, calendar_id, [], time_min)


def publish(
    service: Any, calendar_id: str, blocks: list[Block], time_min: str, at_once: bool = False
) -> tuple[int, int, int]:
    """Make the calendar from `time_min` on match the blocks; returns (created, changed, deleted).
    Events changed or added in Google are overwritten: the calendar is a view of the plan. `at_once`: another device of
    yours may be putting the same plan there just now, so what's made here is looked at again, and of two of one block
    the first by id stays, whichever of them looks."""
    have: dict[str | None, list[dict[str, Any]]] = {}
    for e in sorted(events(service, calendar_id, time_min), key=lambda e: str(e["id"])):
        have.setdefault(e.get("extendedProperties", {}).get("private", {}).get(KEY), []).append(e)
    created = changed = 0
    api = service.events()
    for block in blocks:
        body = event_body(block)
        existing = have.pop(block.key, [])
        if not existing:
            api.insert(calendarId=calendar_id, body=body).execute()
            created += 1
            continue
        first, *extra = existing
        have[None] = have.get(None, []) + extra
        if not same(first, body):
            api.update(calendarId=calendar_id, eventId=first["id"], body=body).execute()
            changed += 1
    stale = [e for group in have.values() for e in group]
    for e in stale:
        delete_event(service, calendar_id, e["id"])
    if created and at_once:
        again = publish(service, calendar_id, blocks, time_min)
        return created + again[0], changed + again[1], len(stale) + again[2]
    return created, changed, len(stale)


def event_body(block: Block) -> dict[str, Any]:
    at = "date" if block.all_day else "dateTime"
    return {
        "summary": block.title,
        "start": {at: block.start},
        "end": {at: block.end},
        "status": "tentative" if block.tentative else "confirmed",
        "transparency": "transparent",  # free, as on the Mac: read back from anywhere, it blocks no time (23 Dec)
        "description": block.link or "",
        "extendedProperties": {"private": {KEY: block.key}},
    }


def same(event: dict[str, Any], body: dict[str, Any]) -> bool:
    # Google gives times back in the calendar's offset, so compare instants rather than strings.
    def moment(part: dict[str, Any]) -> datetime | None:
        return datetime.fromisoformat(part["dateTime"]) if "dateTime" in part else None

    return (
        event.get("summary") == body["summary"]
        and event.get("status") == body["status"]
        and event.get("transparency") == body["transparency"]
        and (event.get("description") or "") == body["description"]
        and moment(event.get("start", {})) == moment(body["start"])
        and moment(event.get("end", {})) == moment(body["end"])
        and event.get("start", {}).get("date") == body["start"].get("date")  # an all-day event's days (a break)
        and event.get("end", {}).get("date") == body["end"].get("date")
    )
