"""The Mac's calendars, fed in by the Mac app: it posts what EventKit sees, and the sync job reads each
calendar you switched on from that, as it reads Google's, within the minute. A Mac calendar starts on unless it is a
copy of one Friday reads from Google (the same name), a subscription or birthdays; its events skip the inbox, as they
did in the Mac app.

Changes go the other way too: an event of a Mac calendar that may be changed, edited or deleted here, is queued
(`eventwrites.queue_event_write`), and the Mac app makes the change through EventKit (`mac_writes`, then
`mac_written`), so a Google calendar on the Mac gets it from the Mac's own sync. So does a new event made here for one
of the Mac's calendars (27 Oct: your Gmail calendar comes in through the Mac): the Mac app makes it, and the answer
ties it to the event here, as a calendar's events are tied to theirs, so the next reading finds it, not a new one.

A one-off event's id carries its start, so a move gives it a new one: the answer brings the event as it now is, and
its raw input (and the last reading the Mac posted) take the new id and times, so the next sync finds nothing new
rather than a vanished event and a new one."""

import json
import re
from dataclasses import replace
from datetime import date, datetime
from typing import Any

from friday.api.commands import (
    CalendarSetInput,
    Changed,
    MacCalendar,
    MacEvent,
    MacSyncInput,
    MacWriteStartInput,
    MacWrittenInput,
)
from friday.api.types import Empty
from friday.api.views import GoogleCalendarOut, MacWriteOut
from friday.commands.ahead import from_mac, keep, read_ahead, window_end
from friday.commands.calendars import calendar_set, editable, natural, source_of
from friday.commands.eventwrites import (
    MAX_TRIES,
    alarms,
    changed_meanwhile,
    deleted_meanwhile,
    event_body,
    keep_description,
    land,
    mac_calendar_ids,
    own,
    realerted,
    relink,
    relocated,
    remember,
    renamed,
    retimed,
    saved,
)
from friday.commands.lastread import FIELDS, input_times, last_read
from friday.commands.places import SENT_HERE
from friday.commands.registry import Ctx, command, query
from friday.commands.taken_off import back_here, let_go, took, went_through, without
from friday.commands.underway import finish, take, wait
from friday.commands.unsent import DELETES
from friday.core.calendars import nearest_pigment
from friday.core.db import one, rows
from friday.core.items import FieldError, Item
from friday.core.numbers import in_order
from friday.core.time import format_local, format_utc, local_midnight, parse_utc, to_local, to_utc
from friday.planner.store import kv_get, link_here, links_here, load_item
from friday.sync import gcal

OFF_TYPES = ("subscription", "birthday")
# the Mac app's "<EventKit identifier>@<occurrence start, Unix seconds>"; a whole day's start is its midnight in UTC
OCCURRENCE = re.compile(r"^(.+)@(\d+)$")


@command("mac_sync", logged=False)  # a reading of the Mac's calendars, like the sync job's of Google: nothing to undo
def mac_sync(ctx: Ctx, inp: MacSyncInput) -> Changed:
    """The Mac's calendars and their events between `since` and `until`, from the Mac app."""
    try:
        window = {"since": parse_utc(inp.since), "until": parse_utc(inp.until)}
    except ValueError as error:
        raise FieldError("since", f"times need an offset: {error}") from None
    if window["until"] <= window["since"]:
        raise FieldError("until", "until comes before since")
    named = source_names(inp.calendars)
    known = {c.id for c in inp.calendars}
    strays = {e.calendar for e in inp.events} - known
    if strays:
        raise FieldError("events", f"events on calendars not listed: {', '.join(sorted(strays))}")
    unread = {c.id for c in inp.calendars if c.unread}
    if said := unread & {e.calendar for e in inp.events}:
        raise FieldError("events", f"events on a calendar that wasn't read: {', '.join(sorted(said))}")
    for e in inp.events:  # a time that isn't one, taken, broke every later read of its calendar (24 Nov)
        try:
            for at in (e.start, e.end):
                (date.fromisoformat if e.all_day else datetime.fromisoformat)(at)
        except ValueError:
            raise FieldError("events", f"{e.title or e.id}: {e.start} to {e.end} isn't a time") from None
    # Friday's own weeks are read as Google's are; past them (the Mac app reads a year), kept ahead (commands/ahead.py)
    cut = window_end(ctx.settings, ctx.now_utc)
    cut_local = ctx.local(format_utc(cut))[:16]
    events: dict[str, list[dict[str, Any]]] = {c.id: [] for c in inp.calendars}
    later: dict[str, list[dict[str, Any]]] = {c.id: [] for c in inp.calendars}
    for e in inp.events:
        starts = f"{e.start}T00:00" if e.all_day else ctx.local(format_utc(parse_utc(e.start)))[:16]
        (later if starts >= cut_local else events)[e.calendar].append(google_shape(e))
    # one it lists and couldn't read (the desktop's on Linux come and go: Linux/calendars.py) keeps what was read last
    before = kv_get(ctx.conn, "mac_events", {}, ctx.user_id) if unread else {}
    events |= {cid: before.get(cid, []) for cid in unread}
    listed = [c.model_dump(exclude={"unread"}) | {"source_name": named[c.id]} for c in inp.calendars]
    seed(ctx, inp.calendars, named)
    keep_one_offs(ctx, inp.events)
    keep_whole_days(ctx, inp.events)
    put(ctx, "mac_calendars", listed)
    stop_reading_the_plan(ctx, plans_copy(ctx, inp.calendars))
    put(ctx, "mac_events", events)
    put(ctx, "mac_window", window | {"until": min(window["until"], cut)})
    if window["until"] > cut:  # a Mac app that reads past Friday's weeks
        read = [c for c in inp.calendars if not c.unread]
        keep_ahead(ctx, read, events, later, ctx.local(format_utc(window["until"]))[:16])
    put(ctx, "mac_sync_now", ctx.now_text)
    n = len(inp.events)
    return Changed(message=f"Read {n} event{'' if n == 1 else 's'} on {len(inp.calendars)} Mac calendars")


@query("mac_calendars")
def mac_calendars(ctx: Ctx, inp: Empty) -> list[GoogleCalendarOut]:
    """The Mac's calendars as the Mac app last saw them, alphabetized, with whether each is read and how."""
    google = {c["name"] for c in kv_get(ctx.conn, "google_calendars", [], ctx.user_id)}
    out = []
    for c in kv_get(ctx.conn, "mac_calendars", [], ctx.user_id):
        source = source_of(ctx, c["id"], "mac")
        config = json.loads(source["config"]) if source else {}
        synced = source and source["last_sync_utc"]
        out.append(
            GoogleCalendarOut(
                id=c["id"],
                name=c["source_name"],
                primary=False,
                on=bool(source and source["enabled"]),
                kind=config.get("kind") or "auto",
                trusted=bool(source and source["trusted"]),
                last_sync=format_local(to_local(parse_utc(synced), ctx.tz)) if synced else None,
                error=source["last_error"] if source else None,
                writable=c.get("writable", False),
                color=nearest_pigment(c.get("color")),
                editable=editable(config, c),  # the Mac app saves changes made here back to it
                account=c.get("account") or None,
                also_google=c["name"] in google,
            )
        )
    return sorted(out, key=lambda c: natural(c.name))


@query("mac_writes")
def mac_writes(ctx: Ctx, inp: Empty) -> list[MacWriteOut]:
    """Changes to the Mac's events waiting for the Mac app, oldest first: what you changed of an event, its times,
    title, place or alert (never its notes, which Friday doesn't read from the Mac); or a delete. What follows a move,
    a delete or a new event waits for it: the Mac app looks for an event on the calendar a change names, and one already
    moved wasn't there, so it was made again beside it (23 Dec, the audit)."""
    return waiting_for_mac(ctx)


def waiting_for_mac(ctx: Ctx, only: int | None = None) -> list[MacWriteOut]:
    """`mac_writes`, or those of one event."""
    links = links_here(ctx.conn, ctx.user_id)
    mac = mac_calendar_ids(ctx.conn, ctx.user_id)
    out: list[MacWriteOut] = []
    first: set[int] = set()  # the events with one of those to make first
    for job in rows(
        ctx.conn,
        "SELECT * FROM event_writes w WHERE user_id = ? AND done_utc IS NULL AND tries < ? "
        f"AND (? IS NULL OR item_id = ?) AND {SENT_HERE} ORDER BY {in_order('w')}",
        [ctx.user_id, MAX_TRIES, only, only],
    ):
        if job["item_id"] in first:
            continue
        link = links.get(job["item_id"])
        item = load_item(ctx.conn, job["item_id"], ctx.user_id)
        if link is None and job["calendar_id"] in mac and job["op"] in ("save", "move"):
            first.add(job["item_id"])
            # deleted here since, yet maybe made already (its answer lost): the Mac app says, and it goes there too
            wanted = item is not None and (item.status == "todo" or job["taken_utc"])
            if item is not None and wanted and item.start_utc and item.end_utc:
                out.append(created(ctx, job, item))
            continue
        if link is None or link.kind != "mac" or not link.calendar_id:
            continue
        where = {
            "id": job["id"],
            "calendar": link.calendar_id,
            "event": occurrence_of(ctx, link.source_id, link.event_id),
        }
        if job["op"] == "move":  # to another of the Mac's calendars; elsewhere: deleted here, made there (`moved`)
            to = job["calendar_id"] or ""
            if to == link.calendar_id:
                continue  # it's there already
            first.add(job["item_id"])
            out.append(MacWriteOut(op="move", to=to, **where) if to in mac
                       else MacWriteOut(op="delete", moving=True, **where))  # fmt: skip
        elif job["op"] in DELETES:
            if back_here(ctx.conn, job, links):
                continue  # tried, and back here since: a change to it finds out whether it went (`remake`)
            first.add(job["item_id"])
            out.append(MacWriteOut(op=job["op"], **where))
        elif job["op"] == "repeat":
            out.append(MacWriteOut(op="repeat", rule=job["rule"], **where))
        elif job["op"] == "end_repeat":  # its repeat's end only: the rest of the calendar's rule stays as it is
            out.append(MacWriteOut(op="end_repeat", rule=job["rule"] or "", **where))
        elif item is not None and item.status == "todo" and item.start_utc and item.end_utc:
            body = event_body(item, ctx.tz)
            day = "date" in body["start"]
            when = "date" if day else "dateTime"
            title = item.title if renamed(ctx.conn, item) else None
            place = (item.location or "") if relocated(ctx.conn, item) else None
            alerts = alarms(item) if realerted(ctx.conn, item) else None
            moved = retimed(ctx.conn, item, ctx.tz)
            start, end = (body[side][when] if moved else None for side in ("start", "end"))
            out.append(MacWriteOut(op="save", title=title, start=start, end=end, all_day=day, location=place,
                                   alerts=alerts, **where))  # fmt: skip
    return out


def created(ctx: Ctx, job: dict[str, Any], item: Any) -> MacWriteOut:
    """A new event for the Mac app to make on one of the Mac's calendars: all of it, as Friday has it."""
    body = event_body(item, ctx.tz)
    when = "date" if "date" in body["start"] else "dateTime"
    return MacWriteOut(
        id=job["id"],
        op="create",
        calendar=job["calendar_id"],
        title=item.title,
        start=body["start"][when],
        end=body["end"][when],
        all_day=when == "date",
        location=item.location or None,
        notes=item.notes or None,
        alerts=alarms(item),
    )


@command("mac_write_start", logged=False)  # the Mac app's, as `mac_written`: nothing of yours to undo
def mac_write_start(ctx: Ctx, inp: MacWriteStartInput) -> Changed:
    """The Mac app is about to make a change it was given (`mac_writes`): from now on it counts as sent.
    An undo then has the calendar told how it is instead (24 Dec, the audit: undone just then, the event stayed gone
    from the Mac's calendar, and the next reading took it from Friday too). Refused when it's no longer wanted: taken
    back since, or replaced; the Mac app then leaves it."""
    job = one(ctx.conn, "SELECT item_id FROM event_writes WHERE id = ? AND user_id = ?", [inp.id, ctx.user_id])
    if job is None or all(w.id != inp.id for w in waiting_for_mac(ctx, job["item_id"])):
        raise FieldError("id", f"change {inp.id} isn't waiting any more")
    take(ctx.conn, inp.id, ctx.now_text)
    return Changed(message="Go ahead")


@command("mac_written", logged=False)  # the Mac app's report, like `mac_sync`: nothing of yours to undo
def mac_written(ctx: Ctx, inp: MacWrittenInput) -> Changed:
    """What the Mac app made of a change: done, with the event as it now is; or why not, tried again
    up to five times (then the status line says so)."""
    job = one(ctx.conn, "SELECT * FROM event_writes WHERE id = ? AND user_id = ?", [inp.id, ctx.user_id])
    if job is None:
        raise FieldError("id", f"no change {inp.id} is waiting")
    if job["done_utc"]:
        return Changed(message="Already saved")
    if not inp.ok and inp.later:
        wait(ctx.conn, job, job["error"], job["tries"])
        return Changed(message="Kept, for when it can be")
    if not inp.ok and inp.gone and job["op"] == "save" and remake(ctx, job):
        return Changed(message="Not on your calendar any more: made again")
    if not inp.ok:
        wait(ctx.conn, job, (inp.error or "failed")[:300], job["tries"] + 1)
        if job["op"] in DELETES and back_here(ctx.conn, job):  # back here since: only the rest is to go now
            without(ctx.db, job | {"taken_utc": None}, ctx.now_text)
        return Changed(message="Kept, to try again")
    # what it made of it first, then done: a failure between leaves the change to be asked for again, not done with
    # the event's raw input still under its old id (which the next reading would take for gone)
    tied = link_here(ctx.conn, ctx.user_id, job["item_id"]) is not None
    if job["op"] in DELETES:
        took(ctx.conn, job, link_here(ctx.conn, ctx.user_id, job["item_id"]))
        went_through(ctx.conn, job, ctx.now_text)
    elif job["op"] == "move" and tied:
        moved(ctx, job, inp.event, inp.notes)
    elif inp.event is not None and job["op"] in ("save", "repeat", "move"):
        # repeating now, this time's id carries its start, as every occurrence's does: the raw input takes it
        if tied:
            settle(ctx, job, inp.event)
        else:
            made = adopt(ctx, job, inp.event)
            if not deleted_meanwhile(ctx.conn, job["item_id"], ctx.user_id, ctx.now_utc) and made is not None:
                changed_meanwhile(ctx.conn, made, ctx.tz, ctx.user_id, ctx.now_utc)  # while the Mac made it
    finish(ctx.conn, inp.id, ctx.now_text)
    said = {
        "save": "Saved to your calendar",
        "repeat": "Repeats in your calendar",
        "end_repeat": "Its end is in your calendar",
        "move": "Moved",
    }
    return Changed(message=said.get(job["op"], "Deleted from your calendar"))


def moved(ctx: Ctx, job: dict[str, Any], event: MacEvent | None, description: str | None = None) -> None:
    """A move the Mac app made (commands/moving.py): on another of the Mac's calendars, the event's record moves with
    it (its id there) and takes it as it now is; deleted from the Mac's to go to Google's or only Friday, it lands
    there (`eventwrites.land`) with its `description`, which Friday doesn't otherwise read from the Mac."""
    link = link_here(ctx.conn, ctx.user_id, job["item_id"])
    if link is None:
        return
    to = job["calendar_id"] or ""
    if to in mac_calendar_ids(ctx.conn, ctx.user_id) and event is not None:
        shaped = google_shape(event)
        relink(ctx.conn, job["item_id"], link, to, "mac", shaped["id"], ctx.user_id)
        settle(ctx, job, event)
        # and in the last reading the Mac posted, as for a new one (`adopt`): read before the next came, that one, from
        # before the move, said it was gone from where it is now, and dropped it (23 Dec, the audit)
        posted = kv_get(ctx.conn, "mac_events", {}, ctx.user_id)
        if link.calendar_id in posted:
            posted[link.calendar_id] = [e for e in posted[link.calendar_id] if e.get("id") != link.event_id]
        put(ctx, "mac_events", with_event(posted, to, shaped))
    else:
        if (item := load_item(ctx.conn, job["item_id"], ctx.user_id)) is not None:
            keep_description(ctx.conn, item, {"description": description})
        land(ctx.conn, job["item_id"], link, to, ctx.now_utc, ctx.user_id)


def remake(ctx: Ctx, job: dict[str, Any]) -> bool:
    """A change to an event whose copy on the Mac's calendar is gone (31 Oct: one Saturday of a Salsa made here had
    gone from Google, and moving it failed five times, then sat in the status line): the event lets go of the copy,
    and the change becomes a new event on that calendar, made as Friday has it. Whether it did."""
    link = link_here(ctx.conn, ctx.user_id, job["item_id"])
    item = load_item(ctx.conn, job["item_id"], ctx.user_id)
    if link is None or link.kind != "mac" or link.calendar_id not in mac_calendar_ids(ctx.conn, ctx.user_id):
        return False
    if item is None or item.status != "todo" or not item.start_utc:
        return False
    let_go(ctx.conn, job["item_id"], link)
    again = {"calendar_id": link.calendar_id, "tries": 0, "error": None, "taken_utc": None}
    ctx.db.update("event_writes", {"id": job["id"]}, again)
    return True


def adopt(ctx: Ctx, job: dict[str, Any], event: MacEvent) -> Item | None:
    """A new event the Mac app made becomes one of its calendar's events here: a raw input as the next reading will
    make it, and the accepted suggestion that ties it to the event (`eventwrites.remember`), so that reading finds it
    seen rather than new, and later changes here go back to it. Gives the event as it was made."""
    item = load_item(ctx.conn, job["item_id"], ctx.user_id)
    source = source_of(ctx, job["calendar_id"], "mac")
    if item is None or source is None:
        return None
    shaped = google_shape(event)
    # as it was made: you may have changed it here since the Mac app was handed it
    start, end = (moment(at, ctx.tz) for at in (event.start, event.end))
    made = replace(item, title=event.title.strip() or item.title, location=event.location.strip() or None,
                   alert_min=event.alert_min if says_alert(event) else item.alert_min,
                   start_utc=start, end_utc=end)  # fmt: skip
    remember(ctx.conn, source["id"], shaped, ctx.now_utc, ctx.user_id, made)
    # and the last reading the Mac posted has it, as `settle` does for a changed one: read by the sync job before the
    # next reading came, that one (from before it was made) said it was gone, and dropped it (6 Dec, a birthday)
    put(ctx, "mac_events", with_event(kv_get(ctx.conn, "mac_events", {}, ctx.user_id), job["calendar_id"], shaped))
    return made


def with_event(posted: dict[str, list[dict[str, Any]]], calendar: str, shaped: dict[str, Any]) -> dict[str, Any]:
    """The Mac's last reading with an event on `calendar` too, made or moved there since."""
    mine = posted.get(calendar)
    if mine is not None and all(e.get("id") != shaped["id"] for e in mine):
        mine.append(shaped)
    return posted


def settle(ctx: Ctx, job: dict[str, Any], event: MacEvent) -> None:
    """The event as the Mac app left it is what Friday last read of it (`eventwrites.saved`): the raw input takes its
    (maybe new) id and what was saved, and the last reading the Mac posted takes the event, in case the sync job reads
    that before the next one."""
    link = link_here(ctx.conn, ctx.user_id, job["item_id"])
    if link is None or link.kind != "mac":
        return
    shaped = google_shape(event)
    taken = one(
        ctx.conn,
        "SELECT id FROM raw_inputs WHERE source_id = ? AND external_id = ? AND external_id != ?",
        [link.source_id, shaped["id"], link.event_id],
    )
    if taken is None:
        saves = job["op"] == "save"
        later = f"({in_order('w')}) > ({in_order('sent')})"
        waits = one(ctx.conn, "SELECT w.id FROM event_writes w, event_writes sent WHERE w.item_id = ? AND sent.id = ? "
                    f"AND {later} AND w.op = 'save' AND w.done_utc IS NULL", [job["item_id"], job["id"]])  # fmt: skip
        sent = made_there(ctx, job, event, link, waits is not None) if saves else {}
        if saves and waits is None and says_alert(event):
            # nothing more of yours to send: an alert the calendar didn't take isn't promised here
            ctx.db.update("items", {"id": job["item_id"]}, {"alert_min": event.alert_min})
            sent["alert_min"] = event.alert_min
        times = saves and (waits is not None or as_here(ctx, job["item_id"], shaped))
        saved(ctx.conn, link.source_id, link.event_id, shaped, ctx.now_utc, job["item_id"], sent, times)
    posted = kv_get(ctx.conn, "mac_events", {}, ctx.user_id)
    if link.calendar_id in posted:
        posted[link.calendar_id] = [shaped if e.get("id") == link.event_id else e for e in posted[link.calendar_id]]
        put(ctx, "mac_events", posted)


def as_here(ctx: Ctx, item_id: int, shaped: dict[str, Any]) -> bool:
    """Whether the event the Mac app saved has the times it has in Friday: sent, or the same. Others were changed on
    the calendar by themselves, and are for the next reading to find."""
    item = load_item(ctx.conn, item_id, ctx.user_id)
    if item is None or not item.start_utc or not item.end_utc:
        return True
    return input_times(json.dumps(shaped), ctx.tz) == (parse_utc(item.start_utc), parse_utc(item.end_utc))


def says_alert(event: MacEvent) -> bool:
    """Whether the Mac app said the event's alert, none being one; a Mac app from before alerts didn't (21 Dec)."""
    return "alert_min" in event.model_fields_set


def made_there(ctx: Ctx, job: dict[str, Any], event: MacEvent, link: Any, waits: bool) -> dict[str, Any]:
    """Which of an event's title, place and alert a save set: those that aren't as last read there, and are as Friday
    has them now or may have been when the Mac app was handed the save (you've changed the event again since: that
    waits behind this one). Any other was changed there by itself."""
    item = load_item(ctx.conn, job["item_id"], ctx.user_id)
    raw = one(ctx.conn, "SELECT content FROM raw_inputs WHERE source_id = ? AND external_id = ?",
              [link.source_id, link.event_id])  # fmt: skip
    if item is None or raw is None:
        return {}
    known = json.loads(raw["content"] or "{}")
    before = {"title": known.get("summary"), "location": known.get("location"),
              "alert_min": (last_read(ctx.conn, job["item_id"]) or {}).get("alert_min", "never read")}  # fmt: skip
    has = {"title": event.title.strip(), "location": event.location.strip() or None,
           "alert_min": event.alert_min if says_alert(event) else before["alert_min"]}  # fmt: skip
    mine = own(item)
    return {f: has[f] for f in FIELDS if has[f] != before[f] and (has[f] == mine[f] or waits)}


def moment(at: str, tz: str) -> str:
    """An event's start or end as Friday keeps it: a moment, or a whole day's midnight on your clock."""
    return format_utc(parse_utc(at) if "T" in at else to_utc(local_midnight(date.fromisoformat(at)), tz))


def event_id(e: MacEvent) -> str:
    """The event's id in Friday: a repeat's occurrence keeps the start the Mac app adds (that's what tells its
    occurrences apart), a one-off event drops it, so moving it in Calendar keeps it the same event."""
    found = OCCURRENCE.match(e.id)
    return found[1] if found and not e.series else e.id


def keep_one_offs(ctx: Ctx, events: list[MacEvent]) -> None:
    """One-off events read before their ids lost the start (`event_id`) take the new id, so they aren't taken for
    gone and made again: each raw input whose id is that event's identifier and a start, if it's the only one."""
    by_calendar: dict[str, list[MacEvent]] = {}
    for e in events:
        if not e.series and event_id(e) != e.id:
            by_calendar.setdefault(e.calendar, []).append(e)
    for calendar, found in by_calendar.items():
        source = source_of(ctx, calendar, "mac")
        if source is None:
            continue
        stored = rows(  # what's still current: an event moved before had its old reading set aside as gone
            ctx.conn,
            "SELECT id, external_id FROM raw_inputs WHERE source_id = ? AND status != 'ignored'",
            [source["id"]],
        )
        have = {r["external_id"] for r in stored}
        old: dict[str, list[int]] = {}
        for r in stored:
            if m := OCCURRENCE.match(r["external_id"]):
                old.setdefault(m[1], []).append(r["id"])
        for e in found:
            bare = event_id(e)
            if bare not in have and len(old.get(bare, [])) == 1:
                ctx.db.update("raw_inputs", {"id": old[bare][0]}, {"external_id": bare})
                have.add(bare)


def keep_whole_days(ctx: Ctx, events: list[MacEvent]) -> None:
    """A repeat's whole-day time known under another id takes the one it comes with now, by its series and its date,
    if it's the only one of that day (23 Dec, the audit: the Mac app named a whole day by the Mac's own midnight, so
    on a trip every birthday came under a new id, and the ones here were dropped as gone). One time of a repeat made a
    whole day, or timed again, is carried the same way: its id changes with that."""
    by_calendar: dict[str, list[MacEvent]] = {}
    for e in events:
        if e.series and OCCURRENCE.match(e.id):
            by_calendar.setdefault(e.calendar, []).append(e)
    for calendar, found in by_calendar.items():
        source = source_of(ctx, calendar, "mac")
        if source is None:
            continue
        stored = rows(
            ctx.conn, "SELECT id, external_id, status, content FROM raw_inputs WHERE source_id = ?", [source["id"]]
        )
        have = {r["external_id"]: r for r in stored}
        here = {e.id for e in found}
        old: dict[tuple[str, str], list[tuple[dict[str, Any], bool]]] = {}  # and whether it was a whole day
        for r in stored:
            m = OCCURRENCE.match(r["external_id"])
            if m is None or r["external_id"] in here or r["status"] == "ignored":
                continue
            start = json.loads(r["content"] or "{}").get("start") or {}
            day = start.get("date") or (start.get("dateTime") or "")[:10]
            old.setdefault((m[1], day), []).append((r, "date" in start))
        for e in found:
            known = have.get(e.id)
            if known is not None and known["status"] != "ignored":
                continue
            was = old.get((e.id.rpartition("@")[0], e.start[:10]), [])
            if len(was) != 1 or not (e.all_day or was[0][1]):
                continue  # a timed one's start is its id: another start is another time
            if known is not None:  # one gone before, under this very id (London in winter, whose midnight is UTC's)
                ctx.db.update("raw_inputs", {"id": known["id"]}, {"external_id": f"{e.id} before {known['id']}"})
            ctx.db.update("raw_inputs", {"id": was[0][0]["id"]}, {"external_id": e.id})


def occurrence_of(ctx: Ctx, source_id: int, external_id: str) -> str:
    """The id the Mac app finds an event by: a one-off's (`event_id`) with its start on the calendar put back."""
    if OCCURRENCE.match(external_id):
        return external_id
    raw = one(
        ctx.conn, "SELECT content FROM raw_inputs WHERE source_id = ? AND external_id = ?", [source_id, external_id]
    )
    start = (json.loads(raw["content"] or "{}").get("start") or {}) if raw else {}
    if "dateTime" in start:
        seconds = int(datetime.fromisoformat(start["dateTime"]).timestamp())
    elif "date" in start:  # a whole day is named by its midnight in UTC, wherever the Mac is
        seconds = to_utc(local_midnight(date.fromisoformat(start["date"])), "UTC") * 60
    else:
        return external_id
    return f"{external_id}@{seconds}"


def keep_ahead(ctx: Ctx, calendars: list[Any], posted: dict[str, list[dict[str, Any]]],
               later: dict[str, list[dict[str, Any]]], until: str) -> None:  # fmt: skip
    """Each Mac calendar's events past Friday's weeks, read as its kind reads (as `read_mac` reads it), kept ahead;
    its repeats past what the app posted (`until`, local), drawn on the phone from their rules."""
    from friday.commands.fetching import event_reading  # noqa: PLC0415 (the sync job imports this module's reader)

    found = rows(ctx.conn, "SELECT id, config FROM sources WHERE user_id = ? AND kind = 'mac'", [ctx.user_id])
    configs = [(r["id"], json.loads(r["config"])) for r in found]
    sources = {config.get("calendar"): (source_id, config.get("kind")) for source_id, config in configs}
    tz, all_day = ctx.settings["time"].timezone or "UTC", ctx.settings["gcal"].include_all_day
    for c in calendars:
        if c.id not in sources:
            continue
        source_id, kind = sources[c.id]
        way = event_reading(ctx.settings, kind, all_day)
        repeats = from_mac(posted[c.id] + later[c.id], tz, way, until)
        keep(ctx.conn, ctx.user_id, source_id, read_ahead(later[c.id], tz, way), ctx.now_text, repeats, tz)


def google_shape(e: MacEvent) -> dict[str, Any]:
    """An event as Google gives one, so the Mac's go through the same reading (`ics.google_event`)."""
    when = "date" if e.all_day else "dateTime"
    shaped: dict[str, Any] = {"id": event_id(e), "summary": e.title, "start": {when: e.start}, "end": {when: e.end}}
    if e.series:
        shaped["recurringEventId"] = e.series
    if e.series and e.rule:
        shaped["recurrence"] = e.rule  # kept with the event, read as Google's is (commands/fetching.py)
    if e.series and e.series_start:
        shaped["seriesStart"] = {when: e.series_start}  # where its rule counts from (commands/ahead.from_mac)
    if e.series and e.zone:
        shaped["start"]["timeZone"] = e.zone  # as Google names it: whose clock its rule is in
    if e.free:
        shaped["transparency"] = "transparent"
    if e.declined:
        shaped["attendees"] = [{"self": True, "responseStatus": "declined"}]
    if e.guests:  # counted, not named: only that it has them is said (ics.beside)
        shaped["attendees"] = [*shaped.get("attendees", []), *({} for _ in range(e.guests))]
    if e.call:
        shaped["conferenceData"] = {"entryPoints": [{"entryPointType": "video"}]}
    if e.location.strip():
        shaped["location"] = e.location.strip()
    # its alarm, as Google says its own reminder (none: none); only a whole day's may come after its start, its
    # midnight (23 Dec, the audit: "On day of event (9 AM)" read "On the day at 12am")
    alert = e.alert_min if e.all_day or e.alert_min is None else max(0, e.alert_min)
    shaped["reminders"] = gcal.reminders(alert)
    return shaped


def source_names(calendars: list[MacCalendar]) -> dict[str, str]:
    """Each calendar's name in Friday: its own, or with its account when two share a name ("Calendar (iCloud)")."""
    counts: dict[str, int] = {}
    for c in calendars:
        counts[c.name] = counts.get(c.name, 0) + 1
    named = {c.id: f"{c.name} ({c.account or c.type})" if counts[c.name] > 1 else c.name for c in calendars}
    seen: dict[str, int] = {}
    for c in calendars:  # the same name and account twice: numbered, so every calendar is its own source
        seen[named[c.id]] = seen.get(named[c.id], 0) + 1
        if seen[named[c.id]] > 1:
            named[c.id] = f"{named[c.id]} {seen[named[c.id]]}"
    return named


def default_on(c: MacCalendar, google: set[str]) -> bool:
    return c.type not in OFF_TYPES and c.name not in google


def plans_copy(ctx: Ctx, calendars: list[MacCalendar]) -> set[str]:
    """This Mac's calendars that look like the plan Friday publishes to Google, there because the same account is on
    the Mac: called "Friday", in an account that isn't iCloud. Google's own list leaves it out by its id; here there's
    only the name, so one starts off, or stops once, and you can switch it on (23 Dec, the audit: read back as events,
    the plan was planned round, published again, and read back again)."""
    if not (kv_get(ctx.conn, "gcal_publish", {}, ctx.user_id) or {}).get("calendar"):
        return set()
    return {c.id for c in calendars
            if c.name == "Friday" and c.type not in ("local", *OFF_TYPES) and c.account != "iCloud"}  # fmt: skip


def stop_reading_the_plan(ctx: Ctx, copies_of_it: set[str]) -> None:
    """One already read when publishing began stops, its events with it: once, so switched back on it stays on."""
    for calendar in copies_of_it:
        source = source_of(ctx, calendar, "mac")
        config = json.loads(source["config"]) if source else {}
        if source is None or config.get("plans_copy"):
            continue
        if source["enabled"]:
            calendar_set(ctx, CalendarSetInput(id=calendar, on=False, mac=True))
            source = source_of(ctx, calendar, "mac") or source
        config = json.loads(source["config"]) | {"plans_copy": True}
        ctx.db.update("sources", {"id": source["id"]}, {"config": json.dumps(config)})


def seed(ctx: Ctx, calendars: list[MacCalendar], named: dict[str, str]) -> None:
    """A calendar seen for the first time becomes a source; after that Settings decides. A renamed one keeps its
    source and takes the new name."""
    google = {c["name"] for c in kv_get(ctx.conn, "google_calendars", [], ctx.user_id)}
    the_plan = plans_copy(ctx, calendars)
    for c in calendars:
        source = source_of(ctx, c.id, "mac")
        listed = {x.id for x in calendars}
        if source is None:
            stale = rows(
                ctx.conn,
                "SELECT * FROM sources WHERE user_id = ? AND kind = 'mac' AND name = ?",
                [ctx.user_id, named[c.id]],
            )
            if stale and json.loads(stale[0]["config"]).get("calendar") not in listed:
                # the calendar made again under the same name: it takes over the old one's source and settings
                config = json.loads(stale[0]["config"]) | {"calendar": c.id}
                ctx.db.update("sources", {"id": stale[0]["id"]}, {"config": json.dumps(config)})
                continue
            config = json.dumps({"calendar": c.id} | ({"plans_copy": True} if c.id in the_plan else {}))
            on = default_on(c, google) and c.id not in the_plan
            name = free_name(ctx, named[c.id])  # a calendar renamed away may still hold it until it's seen below
            ctx.db.insert("sources", {"kind": "mac", "name": name, "config": config, "trusted": 1, "enabled": int(on)})
        elif source["name"] != named[c.id]:
            taken = ctx.conn.execute(
                "SELECT 1 FROM sources WHERE user_id = ? AND kind = 'mac' AND name = ?", [ctx.user_id, named[c.id]]
            ).fetchone()
            if not taken:
                ctx.db.update("sources", {"id": source["id"]}, {"name": named[c.id]})


def free_name(ctx: Ctx, name: str) -> str:
    """The name, or numbered ("Work 2") while another of the Mac's sources has it."""
    base, n = name, 1
    while ctx.conn.execute(
        "SELECT 1 FROM sources WHERE user_id = ? AND kind = 'mac' AND name = ?", [ctx.user_id, name]
    ).fetchone():
        n += 1
        name = f"{base} {n}"
    return name


def put(ctx: Ctx, key: str, value: Any) -> None:
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": key}, {"value": json.dumps(value)})
