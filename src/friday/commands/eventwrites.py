"""Your events, changed in Friday, saved back to Google Calendar, and to the Mac's calendars.

A change you make to an event read from a calendar you may edit, or an event you make while `gcal.new_events_to`
names a calendar, is queued in `event_writes` by the command, in its transaction (so undoing the command before the
job runs takes it back). The server's job loop sends the queue once a minute. After a write, the raw input the sync
keeps for that event is brought up to date with what Google gave back, so the next sync sees nothing new instead of
suggesting your own change back to you. A new event gets a raw input and an accepted suggestion of its own, as if it
had been read from the calendar: from then on it is one of that calendar's events, changed there or here. Each change
goes through the Google account the calendar is read through.

An event read from one of the Mac's calendars is changed by the Mac app, through EventKit (so a Google calendar the Mac
reads gets it from the Mac's own sync): it asks for the queue (`mac_writes`) and says what it made of each change
(`mac_written`). The job here leaves those to it.
"""

import hashlib
import json
import re
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from googleapiclient.errors import HttpError

from friday.api.commands import Changed
from friday.api.types import Empty
from friday.commands.calendars import editable
from friday.commands.copies import tie
from friday.commands.lastread import last_read, now_has, read_times, times_in
from friday.commands.places import ANYONES, queue
from friday.commands.registry import Ctx, command
from friday.commands.taken_off import back_here, let_go, made_again, took, went_through, without
from friday.commands.underway import as_made, finish, new_event_ids, take, touched, unheard, wait
from friday.commands.unsent import DELETES, NEEDS_OK, for_google, mac_calendar_ids, passed_by_itself, went_through_since
from friday.commands.writer import Writer
from friday.core.db import joined, one, rows
from friday.core.html_text import html_text
from friday.core.items import Item
from friday.core.numbers import device, number_for
from friday.core.plain import kept, passing, status_of
from friday.core.recurrence import local_rule
from friday.core.time import all_day_dates, format_utc, parse_utc
from friday.ingest.ics import beside
from friday.planner.elsewhere import by_id, event_key
from friday.planner.hidden import MAX_TRIES
from friday.planner.store import EventLink, event_link, event_links, kv_get, link_here, load_item, load_settings
from friday.sync import gcal, google_auth

EDITING = (google_auth.EVENTS_SCOPE,)


def queue_event_write(ctx: Ctx, item: Item, op: str, target: str | None = None) -> bool:
    """Queue a save or a delete of an event, when its calendar takes changes from Friday; says whether it did. Changes
    the sync makes (an event changed in Google) are never written back. A new event goes to `target` when given (""
    keeps it only in Friday), else to the calendar Settings names for new events."""
    if item.when != "fixed" or item.id is None or ctx.actor.startswith("sync:"):
        return False
    link = event_link(ctx.conn, ctx.user_id, item.id or 0)
    if link is None and op == "delete" and device(ctx.conn) is not None and item.event_kind != "shove":
        # another device of yours may have put it on a calendar just now: gone from there too (taken_back.as_changed)
        queue(ctx.db, item.id, op, ctx.now_text, device=ANYONES)
        return False
    was = None  # one made on a calendar now: "", it was only in Friday, where an undo puts it back (undo.py)
    if link is None:
        was = ""
        target = ctx.settings["gcal"].new_events_to if target is None else (target or None)
        if item.id in (kv_get(ctx.conn, "friday_only_events", [], ctx.user_id) or []):
            return False  # you kept it only in Friday
        if op != "save" or target is None or item.event_kind == "shove":
            return False
        if target not in new_event_calendars(ctx.conn, ctx.user_id):
            return False  # its account was removed: kept only in Friday until you choose another calendar
        waiting = one(
            ctx.conn,
            "SELECT 1 FROM event_writes WHERE user_id = ? AND item_id = ? AND op = 'save' AND done_utc IS NULL "
            "AND tries < ?",
            [ctx.user_id, item.id, MAX_TRIES],
        )
        if waiting:
            return False  # it's still to be made, and is made as it is then: a second would make it twice
    elif not writes_to(ctx.conn, ctx.user_id, link):
        return False
    queue(ctx.db, item.id, op, ctx.now_text, target, was)
    return True


@command("events_to_calendar")
def events_to_calendar(ctx: Ctx, inp: Empty) -> Changed:
    """Put the events made in Friday that are still to come and on no calendar yet on the one new events go to, so
    your calendar has what Friday has (28 Oct: "put all new events that are in friday also on google"): those made
    before a calendar was chosen for new events, and every time of a repeat made here. One you kept only in Friday
    stays there, and one read from a calendar feed (Canvas) is that feed's."""
    if not ctx.settings["gcal"].new_events_to:
        return Changed(message="Choose where new events go first, in Settings → Calendars")
    from friday.commands.series import calendar_of  # series imports this module

    links = event_links(ctx.conn, ctx.user_id)
    fed = {
        r["item_id"]
        for r in rows(
            ctx.conn,
            "SELECT s.item_id FROM suggestions s JOIN raw_inputs r ON r.id = s.raw_input_id "
            "JOIN sources src ON src.id = r.source_id "
            "WHERE s.user_id = ? AND s.item_id IS NOT NULL AND src.kind = 'ics'",
            [ctx.user_id],
        )
    }
    sent = 0
    for r in rows(
        ctx.conn,
        "SELECT i.id, i.series_id, s.external_id FROM items i LEFT JOIN series s ON s.id = i.series_id "
        "WHERE i.user_id = ? AND i.when_kind = 'fixed' AND i.status = 'todo' AND i.end_utc > ? ORDER BY i.start_utc",
        [ctx.user_id, ctx.now_text],
    ):
        if r["id"] in links or r["id"] in fed or r["external_id"]:
            continue
        item = load_item(ctx.conn, r["id"], ctx.user_id)
        target = calendar_of(ctx, r["series_id"]) if r["series_id"] else None
        if item is not None and queue_event_write(ctx, item, "save", target=target):
            sent += 1
    if not sent:
        return Changed(message="Every event of yours is on a calendar already")
    return Changed(message=f"{sent} event{'s' if sent != 1 else ''} on the way to your calendar")


def new_event_calendars(conn: sqlite3.Connection, user_id: int) -> set[str]:
    """The calendars a new event can be saved to: Google's, through your accounts, and the Mac's that may be changed,
    through the Mac app (27 Oct: your Gmail calendar comes in through the Mac, so a new event goes there that way)."""
    google = {c["id"] for c in kv_get(conn, "google_calendars", [], user_id)}
    others = {c.id for c in by_id(conn, user_id).values() if c.writable}
    return google | mac_calendar_ids(conn, user_id) | others


def writes_to(conn: sqlite3.Connection, user_id: int, link: EventLink) -> bool:
    """Whether changes here go back to the event's calendar: a Google one or one of the Mac's that may be changed, by
    this device or by the one that has it."""
    if link.elsewhere is not None:
        return link.elsewhere.calendar is not None and link.elsewhere.calendar.saves
    source = one(conn, "SELECT kind, config FROM sources WHERE id = ?", [link.source_id])
    if source is None or source["kind"] not in ("gcal", "mac"):
        return False
    config = json.loads(source["config"])
    key = "google_calendars" if source["kind"] == "gcal" else "mac_calendars"
    listed = {c["id"]: c for c in kv_get(conn, key, [], user_id)}
    return editable(config, listed.get(config.get("calendar"), {}))


def event_body(item: Item, tz: str) -> dict[str, Any]:
    """The fields Friday owns: title, notes, place, alert and times (whole days for an all-day event)."""
    assert item.start_utc and item.end_utc
    start, end = parse_utc(item.start_utc), parse_utc(item.end_utc)
    body: dict[str, Any] = {"summary": item.title, "description": item.notes}
    # its alert (21 Dec); Google takes none after the start (a whole day's at 9am on the day, from the Mac's calendars)
    body["reminders"] = gcal.reminders(None if item.alert_min is None else max(0, item.alert_min))
    if item.location:
        body["location"] = item.location
    if (dates := all_day_dates(start, end, tz)) is not None:
        after = dates[1] + timedelta(days=1)
        body |= {"start": {"date": dates[0].isoformat()}, "end": {"date": after.isoformat()}}
    else:
        body |= {"start": {"dateTime": gcal.rfc3339(start)}, "end": {"dateTime": gcal.rfc3339(end)}}
    return body


SENDS = ("summary", "location", "reminders", "start", "end")  # what a change may send, kept as its `rule`


def change_body(conn: sqlite3.Connection, item: Item, tz: str) -> dict[str, Any]:
    """What a change to an event already on a calendar sends: only what you changed here, its times, title, place or
    alert. Friday tidies titles as it reads them ("Chem 2090 Lec (room 200)" is "Chem 2090 Lecture" here) and never
    reads descriptions, so sending either back as it stands would overwrite what the calendar says; and an event moved
    there since Friday last read it was put back by a change of its alert (23 Dec, the audit)."""
    body = event_body(item, tz)
    times = {"start": body["start"], "end": body["end"]} if retimed(conn, item, tz) else {}
    place = {"location": item.location or ""} if relocated(conn, item) else {}
    alert = {"reminders": body["reminders"]} if realerted(conn, item) else {}
    return times | ({"summary": item.title} if renamed(conn, item) else {}) | place | alert


def retimed(conn: sqlite3.Connection, item: Item, tz: str) -> bool:
    """Whether its times aren't the calendar's, as Friday last read them (whenever it can't tell, they're sent)."""
    return read_times(conn, item.id or 0, tz) != (parse_utc(item.start_utc or ""), parse_utc(item.end_utc or ""))


def renamed(conn: sqlite3.Connection, item: Item) -> bool:
    """Whether the title isn't the one Friday made of the calendar's (lastread)."""
    read = last_read(conn, item.id or 0) or {}
    return "title" in read and read["title"] != item.title


def relocated(conn: sqlite3.Connection, item: Item) -> bool:
    """Whether its place isn't the calendar's."""
    read = last_read(conn, item.id or 0) or {}
    return "location" in read and read["location"] != (item.location or None)


def realerted(conn: sqlite3.Connection, item: Item) -> bool:
    """Whether its alert isn't the calendar's (21 Dec). One Friday made has its own; one read before alerts were kept
    keeps the calendar's until it's read again."""
    read = last_read(conn, item.id or 0)
    return read is None or ("alert_min" in read and read["alert_min"] != item.alert_min)


def alarms(item: Item) -> list[int]:
    """Its alert as the Mac app sets alarms: minutes before it starts; [] for none."""
    return [] if item.alert_min is None else [item.alert_min]


class NeedsSignIn(Exception):
    """The calendar's account signed in before "Edit here", so Google won't take changes until it signs in again."""


class NotNow(Exception):
    """The calendar's account didn't answer this round: the rest of its changes wait for the next."""


def write_events(
    conn: sqlite3.Connection, now_utc: int, user_id: int = 1, folder: Path | None = None, google: Any = None
) -> int:
    """Send what's queued, each through its calendar's account; returns how many were saved or deleted. A change waits
    for as long as Google can't take it (`plain.passing`: no internet, Google down, a sign-in to renew), and an account
    that gave no answer is asked once a round; one Google refuses is tried MAX_TRIES times, then the status line says
    so (23 Dec, the audit: five minutes offline, and a change was given up for good)."""
    pending = [job for job in for_google(conn, user_id) if job["tries"] < MAX_TRIES or worth_another(conn, job)]
    if not pending:
        return 0
    apis = google_auth.per_account(google, folder, google_auth.calendar)
    if not apis:
        return 0
    # A stand-in (tests, the demo) may change anything; a real account only once it allowed changing events.
    allowed = None if google is not None or folder is None else google_auth.accounts(folder, EDITING)
    owners = {c["id"]: c.get("account", google_auth.LEGACY) for c in kv_get(conn, "google_calendars", [], user_id)}
    made: dict[str, Any] = {}
    silent: dict[str, str] = {}  # an account that didn't answer this round, and what came instead
    asked = ""

    def google_for(calendar_id: str) -> Any:
        nonlocal asked
        if calendar_id not in owners:
            raise LookupError("that calendar isn't in your Google accounts any more")
        account = google_auth.which(apis, owners[calendar_id])
        if account is None:
            raise LookupError(f"{owners[calendar_id]} isn't connected any more")
        if allowed is not None and account not in allowed:
            raise NeedsSignIn(account)
        if account in silent:
            raise NotNow(silent[account])
        asked = account
        if account not in made:
            made[account] = apis[account]()
        if made[account] is None:
            raise LookupError(f"{account or 'your Google account'} isn't connected any more")
        return made[account]

    settings = load_settings(conn, user_id)
    written = 0
    unsettled: set[int] = set()  # events one of whose changes failed, on which where they are depends
    for waiting in pending:
        if waiting["item_id"] in unsettled:
            continue  # what follows a delete or a move goes to where that leaves the event
        job = take(conn, waiting["id"], format_utc(now_utc))
        if job is None:
            continue  # taken back while the ones before it were sent
        job["maybe_made"] = waiting["taken_utc"] is not None  # sent before, and how it went never heard
        try:
            send(conn, google_for, job, settings, now_utc, user_id)
            finish(conn, job["id"], format_utc(now_utc))
            written += 1
            continue
        except NeedsSignIn:  # the status line asks you to connect that account again
            wait(conn, job, NEEDS_OK, job["tries"], job["maybe_made"])
        except NotNow as said:
            wait(conn, job, str(said), job["tries"], job["maybe_made"])
        except Exception as error:
            waits = passing(error)
            words = kept(error, "The calendar", again=waits)
            if waits and (status_of(error) or 0) < 500:  # down for one event, Google may still take another
                silent[asked] = words
            tries = min(job["tries"], MAX_TRIES - 1) if waits else job["tries"] + 1
            wait(conn, job, words, tries, unheard(error) or (waits and job["maybe_made"]))
        if job["op"] != "save" or job["calendar_id"]:
            unsettled.add(job["item_id"])
    return written


def worth_another(conn: sqlite3.Connection, job: dict[str, Any]) -> bool:
    """A change given up on while Google couldn't be reached, by a Friday from before changes waited for it: sent after
    all, unless the event changed again since and that went through, or a deleted one is back."""
    if not passed_by_itself(job["error"]) or went_through_since(conn, job):
        return False
    return job["op"] != "delete" or job["status"] != "todo"


def deleted_meanwhile(conn: sqlite3.Connection, item_id: int, user_id: int, now_utc: int) -> bool:
    """A new event just made on its calendar, for an item deleted or skipped while it was being made: its delete,
    queued now that there's an event to delete (21 Nov, a user's Friday: Climbing made and deleted in the same minute;
    the Mac app had been handed "make it", the delete found no event yet and queued nothing, and the event it made
    stayed on the calendar). Whether it queued one."""
    item = load_item(conn, item_id, user_id)
    if item is None or item.status not in ("dropped", "skipped"):
        return False
    queue(Writer(conn, user_id), item_id, "delete", format_utc(now_utc))
    return True


def changed_meanwhile(conn: sqlite3.Connection, made: Item, tz: str, user_id: int, now_utc: int) -> bool:
    """A new event just made on its calendar as `made`, changed here while it was being made: a save of it, queued now
    that there's an event to save to (23 Dec, found checking the last audit's: its change found no event yet and
    queued nothing, so its new title, place, alert or time never reached the calendar). Whether it queued one."""
    item = load_item(conn, made.id or 0, user_id)
    if item is None or item.status != "todo" or not item.start_utc or not item.end_utc:
        return False
    before, now = (event_body(i, tz) | {"description": ""} for i in (made, item))  # a change never sends notes
    if before == now:
        return False
    queue(Writer(conn, user_id), item.id or 0, "save", format_utc(now_utc))
    return True


def on_mac(link: Any) -> bool:
    return link is not None and link.kind == "mac"


def take_off(
    conn: sqlite3.Connection, google_for: Callable[[str], Any], job: dict[str, Any], link: Any, now_text: str
) -> None:
    """An event deleted from its calendar, with every later time of its repeat when you said so. Tried before and back
    here since, it isn't: whatever of it did go then is made there again, and only the rest is deleted (24 Dec, the
    audit). What's brought back just as it goes is made there again too. One you moved in Google goes from there."""
    google = google_for(link.calendar_id)
    if back := back_here(conn, job):
        without(Writer(conn, job["user_id"]), job, now_text)
        for time in back:
            if gcal.read_event(google, time["link"].calendar_id, time["link"].event_id) is None:
                made_again(conn, time, job["user_id"], now_text)
        return
    delete = gcal.delete_from if job["op"] == "delete_from" else gcal.delete_event
    if not delete(google, link.calendar_id, link.event_id) and followed(conn, google_for, job, link):
        link = link_here(conn, job["user_id"], job["item_id"])
        delete(google_for(link.calendar_id), link.calendar_id, link.event_id)
    with joined(conn):  # brought back after this, it finds the delete gone, not going
        took(conn, job, link)
        went_through(conn, job, now_text)
        finish(conn, job["id"], now_text)


def send(
    conn: sqlite3.Connection,
    google_for: Callable[[str], Any],
    job: dict[str, Any],
    settings: dict,
    now_utc: int,
    user_id: int,
) -> None:
    item = load_item(conn, job["item_id"], user_id)
    link = link_here(conn, user_id, job["item_id"])
    tz = settings["time"].timezone
    if link is not None and link.kind != "gcal":
        return  # queued before its calendar turned out to be the Mac's: nothing to send to Google
    if job["op"] == "move" and link is not None:  # to another calendar, or only Friday (commands/moving.py)
        if item is not None and link.calendar_id and link.calendar_id != job["calendar_id"]:  # else it's there already
            move_there(conn, google_for, job, item, link, settings, now_utc, user_id)
        return
    if job["op"] == "repeat":
        if item is not None and item.start_utc and link is not None and link.calendar_id:
            repeat_there(conn, google_for(link.calendar_id), link, item, job["rule"], tz)
        return
    if job["op"] == "end_repeat":  # a repeating event's stop date, set in Friday (series_end)
        if link is not None and link.calendar_id:
            gcal.end_repeat(google_for(link.calendar_id), link.calendar_id, link.event_id, job["rule"] or "", tz)
        return
    if job["op"] in DELETES:
        if link is not None and link.calendar_id:
            take_off(conn, google_for, job, link, format_utc(now_utc))
        else:
            took(conn, job, None)
        return
    if item is None or (item.status != "todo" and not (link is None and job["maybe_made"])):
        return  # a change saved before it was ticked done (or skipped): nothing to send, and nothing to delete
    if link is not None and link.calendar_id:
        body = change_body(conn, item, tz)
        if job["maybe_made"]:  # what the last try sent may be there, though it's undone here since
            whole = {"location": ""} | event_body(item, tz)
            body |= {part: whole[part] for part in (job["rule"] or "").split(",") if part in SENDS}
        conn.execute("UPDATE event_writes SET rule = ? WHERE id = ?", [",".join(body), job["id"]])
        if not body:  # its length of prep, its notes, its category: Friday's own
            return
        try:
            made = gcal.save_event(google_for(link.calendar_id), link.calendar_id, link.event_id, body)
        except HttpError as error:
            if error.resp.status not in (404, 410):
                raise
            if followed(conn, google_for, job, link):
                send(conn, google_for, job, settings, now_utc, user_id)
                return
            # gone from the calendar while Friday still has it: made there again, as Friday has it, as a new event
            # (the job says where, so trying it again makes the same one)
            let_go(conn, item.id or 0, link)
            conn.execute("UPDATE event_writes SET calendar_id = ? WHERE id = ?", [link.calendar_id, job["id"]])
            job = job | {"calendar_id": link.calendar_id}
        else:
            saved(
                conn, link.source_id, link.event_id, made, now_utc, item.id or 0, sent_in(body, item), "start" in body
            )
            return
    calendar = job["calendar_id"]  # a move's too, of an event that's on no calendar any more
    if not calendar:  # it was moved off its calendar since: where it's going, it's made as it is now
        return
    source = one(
        conn,
        "SELECT id FROM sources WHERE user_id = ? AND kind = 'gcal' AND json_extract(config, '$.calendar') = ?",
        [user_id, calendar],
    )
    google, its_ids, elsewhere = google_for(calendar), new_event_ids(conn, job, user_id), False
    if item.status == "todo":
        made = has_it_there(conn, google, item.id or 0, calendar)  # put there before you joined your devices, say
        made, was_there = (made, True) if made else gcal.insert_once(google, calendar, its_ids, event_body(item, tz))
        elsewhere = was_there and not job["maybe_made"]  # another device of yours has just made it
    elif (found := gcal.read_one(google, calendar, its_ids)) is not None:
        made = found  # undone or deleted here since that try, which did make it: it goes from there too
    else:
        return
    if load_item(conn, item.id or 0, user_id) is None:  # taken out of Friday for good while Google made it
        gcal.delete_event(google, calendar, made["id"])
        return
    sent = item
    if elsewhere:
        sent = as_made(item, made, tz)
    elif job["maybe_made"]:  # by the last try, its answer lost: what you've changed here since is still to go
        sent = as_made(item, made, tz)
        if touched(made):  # changed there since: kept as Friday sent it, so the next reading finds that change
            sent, made = item, made | {"location": ""} | event_body(item, tz)
    # Tied to the event either way: a calendar Friday doesn't read gets a source of its own, switched off, so the
    # next change patches this event (instead of making another) and a delete finds it.
    source_id = source["id"] if source is not None else quiet_source(conn, calendar, user_id)
    remember(conn, source_id, made, now_utc, user_id, sent)
    if elsewhere and not told_where(conn, item.id or 0):  # what's different there may be what that one hasn't told
        return  # this one yet: once it has, the rest goes there (taken_back.as_changed)
    if not deleted_meanwhile(conn, item.id or 0, user_id, now_utc):  # deleted here while Google made it: there too
        changed_meanwhile(conn, sent, tz, user_id, now_utc)


def followed(conn: sqlite3.Connection, google_for: Callable[[str], Any], job: dict[str, Any], link: Any) -> bool:
    """An event gone from its calendar that's on another of those Friday reads: you moved it in Google since they were
    last read, or another computer did (26 Dec). It's read from there from now on, and what you changed of it here goes
    there; a move out of there says so, for the computer that put it there (elsewhere.taken_off)."""
    listed = {c["id"] for c in kv_get(conn, "google_calendars", [], job["user_id"])}
    reads = "SELECT json_extract(config, '$.calendar') AS id FROM sources WHERE user_id = ? AND kind = 'gcal' "
    for calendar in [r["id"] for r in rows(conn, f"{reads} AND enabled = 1 ORDER BY id", [job["user_id"]])]:
        if calendar == link.calendar_id or calendar not in listed:
            continue
        if gcal.read_event(google_for(calendar), calendar, link.event_id) is not None:
            relink(conn, job["item_id"], link, calendar, "gcal", link.event_id, job["user_id"])
            if job["op"] == "move":
                conn.execute("UPDATE event_writes SET rule = ? WHERE id = ?", [calendar, job["id"]])
            return True
    return False


def told_where(conn: sqlite3.Connection, item_id: int) -> bool:
    """Whether another device of yours has said it has the event on a calendar."""
    on = "SELECT 1 FROM event_places WHERE item_id = ? AND device IS NOT ? AND calendar IS NOT NULL"
    return one(conn, on, [item_id, device(conn)]) is not None


def sent_in(body: dict[str, Any], item: Item) -> dict[str, Any]:
    """Which of its title, place and alert a change sent."""
    return {f: value for f, value in own(item).items() if IN_GOOGLE[f] in body}


def move_there(
    conn: sqlite3.Connection,
    google_for: Callable[[str], Any],
    job: dict[str, Any],
    item: Item,
    link: Any,
    settings: dict,
    now_utc: int,
    user_id: int,
) -> None:
    """A Google event to the calendar the job names: where one account may change both calendars Google moves it (the
    same event, its guests kept) and Friday reads it there from then on; to another account's, it's made there as it is
    here, then deleted here (23 Dec, the audit: Google refused that move, and Friday showed it as moved); to one of the
    Mac's, or out to only Friday, it's deleted here and lands where it goes (`land`). One deleted here meanwhile is
    made where it goes too."""
    to = job["calendar_id"] or ""
    google = {c["id"]: c for c in kv_get(conn, "google_calendars", [], user_id)}
    via = reaches_both(google, link.calendar_id, to) if to in google else None
    if via is not None and has_it_there(conn, google_for(via), item.id or 0, to) is None:
        try:
            moved = gcal.move_event(google_for(via), link.calendar_id, link.event_id, to)
            relink(conn, item.id or 0, link, to, "gcal", moved["id"], user_id)  # the same event: nothing of it was sent
            return
        except HttpError as error:
            across = google.get(link.calendar_id, {}).get("account") != google[to].get("account")
            gone = gcal.read_event(google_for(link.calendar_id), link.calendar_id, link.event_id) is None
            # one account may only look at what another shares with it: made there by that one, as below
            if error.resp.status not in (403, 404, 410) or not (gone or across):
                raise
    event = gcal.read_event(google_for(link.calendar_id), link.calendar_id, link.event_id)
    if event is None and followed(conn, google_for, job, link):
        send(conn, google_for, job, settings, now_utc, user_id)
        return
    if to in google and move_across(conn, google_for, job, item, link, event, settings["time"].timezone, now_utc):
        return
    if event is not None:
        keep_description(conn, item, event)
        gcal.delete_event(google_for(link.calendar_id), link.calendar_id, link.event_id)
    land(conn, job, link, to, now_utc, user_id)


def has_it_there(conn: sqlite3.Connection, google: Any, item_id: int, calendar: str) -> dict[str, Any] | None:
    """The event itself on that calendar already, where another device of yours put it (taken_back.said_last)."""
    said = "SELECT event_id FROM event_places WHERE item_id = ? AND calendar = ? AND device IS NOT ? ORDER BY device"
    ids = [event_key(p["event_id"]) for p in rows(conn, said, [item_id, calendar, device(conn)])]
    return gcal.read_one(google, calendar, ids)


def move_across(
    conn: sqlite3.Connection,
    google_for: Callable[[str], Any],
    job: dict[str, Any],
    item: Item,
    link: Any,
    event: dict[str, Any] | None,
    tz: str,
    now_utc: int,
) -> bool:
    """An event made on another Google calendar as it is here (`event`, None once it's gone from there), then deleted
    here. Already there it isn't made again (24 Dec, the audit: twice on the calendar): Google moved it and its answer
    was lost, an earlier try made it, or it's an invitation both addresses got, whose guests and call stay. Whether
    there was an event to go by."""
    to, target, changed = job["calendar_id"], google_for(job["calendar_id"]), change_body(conn, item, tz)
    its_ids = new_event_ids(conn, job, job["user_id"])
    made = has_it_there(conn, target, item.id or 0, to)
    made = made or gcal.read_event(target, to, link.event_id) or gcal.read_one(target, to, its_ids)
    if made is None and event is None:
        return False
    if made is None:
        carried = {k: event[k] for k in CARRIED if event and k in event}
        made, _ = gcal.insert_once(target, to, its_ids, carried | changed)
    elif changed:
        made = gcal.save_event(target, to, made["id"], changed)
    if event is not None:
        gcal.delete_event(google_for(link.calendar_id), link.calendar_id, link.event_id)
    took_off(conn, job, link)
    source = relink(conn, item.id or 0, link, to, "gcal", made["id"], job["user_id"])
    saved(conn, source, made["id"], made, now_utc, item.id or 0, sent_in(changed, item), "start" in changed)
    return True


# What of an event goes along to another account's calendar; its guests and its video call can't (they're Google's).
CARRIED = ("summary", "description", "location", "start", "end", "transparency", "visibility", "reminders")


def reaches_both(google: dict[str, dict[str, Any]], here: str, there: str) -> str | None:
    """Which of two Google calendars is read through an account that has both; None when no account has."""
    for one_, other in ((here, there), (there, here)):
        account = google.get(one_, {}).get("account", google_auth.LEGACY)
        listed = google.get(other, {})
        if account in (listed.get("accounts") or [listed.get("account", google_auth.LEGACY)]):
            return one_
    return None


def keep_description(conn: sqlite3.Connection, item: Item, event: dict[str, Any]) -> None:
    """An event's description there kept as its notes here before it's deleted there, when it has none of its own (23
    Dec, the audit: a meeting's link went with it)."""
    said = str(event.get("description") or "").strip()
    if said and not (item.notes or "").strip():
        text = html_text(LINK.sub(r"\2 (\1)", said)) if TAGS.search(said) else said
        conn.execute("UPDATE items SET notes = ? WHERE id = ?", [text, item.id])


LINK = re.compile(r"<a\s[^>]*?href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", re.IGNORECASE | re.DOTALL)
TAGS = re.compile(r"</?(?:p|br|a|b|i|u|ul|ol|li|div|span|html-blob)\b[^>]*>", re.IGNORECASE)


def took_off(conn: sqlite3.Connection, job: dict[str, Any], link: Any) -> None:
    """A move says which event it deleted from the calendar it was on, for your other devices (elsewhere.left_since)."""
    conn.execute("UPDATE event_writes SET took = ? WHERE id = ?", [event_key(link.event_id), job["id"]])


def land(conn: sqlite3.Connection, job: dict[str, Any], link: Any, to: str, now_utc: int, user_id: int) -> None:
    """An event gone from the calendar it was moved off: made on the one it's going to (the Mac app makes it there,
    or Google), or kept only in Friday."""
    item_id = job["item_id"]
    let_go(conn, item_id, link)
    took_off(conn, job, link)
    if to:
        queue(Writer(conn, user_id), item_id, "save", format_utc(now_utc), to)
        return
    only_friday(conn, user_id, item_id, True)


def only_friday(conn: sqlite3.Connection, user_id: int, item_id: int, kept: bool) -> None:
    """Whether an event is one you keep only in Friday, on none of your calendars."""
    known = kv_get(conn, "friday_only_events", [], user_id) or []
    only = [i for i in known if i != item_id] + ([item_id] if kept else [])
    if only != known:
        conn.execute("INSERT INTO kv (user_id, key, value) VALUES (?, 'friday_only_events', ?) ON CONFLICT (user_id, "
                     "key) DO UPDATE SET value = excluded.value", [user_id, json.dumps(only)])  # fmt: skip


def link_source(conn: sqlite3.Connection, calendar: str, kind: str, user_id: int) -> int:
    """The source an event on `calendar` is read through: the one Friday reads it by, else (Google's) a quiet one."""
    found = one(
        conn,
        "SELECT id FROM sources WHERE user_id = ? AND kind = ? AND json_extract(config, '$.calendar') = ?",
        [user_id, kind, calendar],
    )
    if found is not None:
        return int(found["id"])
    if kind == "gcal":
        return quiet_source(conn, calendar, user_id)
    return int(conn.execute(
        "INSERT INTO sources (user_id, kind, name, config, trusted, enabled) VALUES (?, 'mac', ?, ?, 0, 0)",
        [user_id, calendar, json.dumps({"calendar": calendar})],
    ).lastrowid or 0)  # fmt: skip


def relink(
    conn: sqlite3.Connection, item_id: int, link: Any, calendar: str, kind: str, event_id: str, user_id: int
) -> int:
    """The event's record moved with it to the calendar it's on now (and its id there): the next reading of either
    calendar finds it where it is, not deleted from one and new on the other. Gives that calendar's source. Known there
    from before (moved off it on the calendar itself, or on both), that record is the event's again, with what was last
    read of it: there's one a calendar (24 Dec, the audit: the move failed on it, and was made a second time)."""
    source = link_source(conn, calendar, kind, user_id)
    known = "SELECT id, content, content_hash, title FROM raw_inputs WHERE source_id = ? AND external_id = ?"
    its, before = one(conn, known, [link.source_id, link.event_id]), one(conn, known, [source, event_id])
    if its is not None and before is not None and before["id"] != its["id"]:
        conn.execute(
            "UPDATE raw_inputs SET content = ?, content_hash = ?, title = ?, status = 'extracted' WHERE id = ?",
            [its["content"], its["content_hash"], its["title"], before["id"]],
        )
        tie(conn, item_id, before["id"], lambda n, fields: update_suggestion(conn, n, fields))
        conn.execute("UPDATE suggestions SET raw_input_id = ? WHERE raw_input_id = ? AND status = 'pending'",
                     [before["id"], its["id"]])  # fmt: skip
        conn.execute("UPDATE raw_inputs SET status = 'ignored' WHERE id = ?", [its["id"]])
        return source
    conn.execute("UPDATE raw_inputs SET source_id = ?, external_id = ? WHERE source_id = ? AND external_id = ?",
                 [source, event_id, link.source_id, link.event_id])  # fmt: skip
    return source


def update_suggestion(conn: sqlite3.Connection, suggestion_id: int, fields: dict[str, Any]) -> None:
    changes = ", ".join(f"{column} = ?" for column in fields)
    conn.execute(f"UPDATE suggestions SET {changes} WHERE id = ?", [*fields.values(), suggestion_id])


def repeat_there(conn: sqlite3.Connection, service: Any, link: Any, item: Item, rule: str, tz: str) -> None:
    """The event made to repeat in its calendar; this time is now the repeat's first, which Google lists under an id
    of its own (the event's and its start), so the event's raw input takes that id at once: the next sync finds this
    time rather than dropping it as gone (the later times join the series). Then, if Google says, what it says of it,
    so that sync finds it unchanged; if it doesn't, the sync reads this time as an edit, which follows the calendar.
    A repeating event's times name their zone, as Google asks (an event Friday made gave only an offset)."""
    body = event_body(item, tz)
    for side in ("start", "end"):
        if "dateTime" in body[side]:
            body[side] = body[side] | {"timeZone": tz}
    gcal.save_event(
        service,
        link.calendar_id,
        link.event_id,
        {
            "recurrence": [f"RRULE:{google_rule(rule, tz, 'date' in body['start'])}"],
            "start": body["start"],
            "end": body["end"],
        },
    )
    start = datetime.fromtimestamp(parse_utc(item.start_utc) * 60, UTC)
    first_id = (
        f"{link.event_id}_{start:%Y%m%d}" if "date" in body["start"] else f"{link.event_id}_{start:%Y%m%dT%H%M%SZ}"
    )
    if not one(
        conn, "SELECT 1 AS yes FROM raw_inputs WHERE source_id = ? AND external_id = ?", [link.source_id, first_id]
    ):
        conn.execute(
            "UPDATE raw_inputs SET external_id = ?, content_hash = '' WHERE source_id = ? AND external_id = ?",
            [first_id, link.source_id, link.event_id],
        )
    try:
        first = gcal.first_instance(service, link.calendar_id, link.event_id, gcal.rfc3339(parse_utc(item.start_utc)))
    except Exception:  # Google down a moment: the sync reads it instead
        return
    if first is not None and first["id"] == first_id:
        text, digest = event_digest(first)
        conn.execute(
            "UPDATE raw_inputs SET content = ?, content_hash = ?, title = ? WHERE source_id = ? AND external_id = ?",
            [text, digest, (first.get("summary") or "").strip(), link.source_id, first_id],
        )


def google_rule(rule: str, tz: str, whole_day: bool = False) -> str:
    """A rule as Google takes it: a timed event's ends (`UNTIL`) in UTC, as RFC 5545 asks, a whole day's on a date (24
    Dec, the audit: a whole day's was sent as a time)."""
    parts = []
    for part in rule.split(";"):
        if part.upper().startswith("UNTIL="):
            until = local_rule(part, tz)[6:]  # on your clock: a date, or a time
            if whole_day:
                part = f"UNTIL={until[:8]}"
            else:
                at = until if "T" in until else f"{until}T235959"
                local = datetime.strptime(at, "%Y%m%dT%H%M%S").replace(tzinfo=ZoneInfo(tz))
                part = f"UNTIL={local.astimezone(UTC):%Y%m%dT%H%M%SZ}"
        parts.append(part)
    return ";".join(parts)


def quiet_source(conn: sqlite3.Connection, calendar: str, user_id: int) -> int:
    """A switched-off source for a Google calendar Friday writes new events to but doesn't read."""
    listed = next((c for c in kv_get(conn, "google_calendars", [], user_id) if c["id"] == calendar), {})
    name = base = listed.get("source_name") or listed.get("name") or calendar
    n = 1
    while one(conn, "SELECT 1 FROM sources WHERE user_id = ? AND kind = 'gcal' AND name = ?", [user_id, name]):
        n += 1
        name = f"{base} {n}"
    return int(
        conn.execute(
            "INSERT INTO sources (user_id, kind, name, config, trusted, enabled) VALUES (?, 'gcal', ?, ?, 0, 0)",
            [user_id, name, json.dumps({"calendar": calendar})],
        ).lastrowid
        or 0
    )


def remember(
    conn: sqlite3.Connection, source_id: int, event: dict[str, Any], now_utc: int, user_id: int, item: Item
) -> None:
    """A new event just made on its calendar becomes one of that calendar's: a raw input as the sync would have read
    it, and the accepted suggestion that ties it to the item, the way a calendar's events are tied to theirs."""
    only_friday(conn, user_id, item.id or 0, False)
    raw = one(conn, "SELECT id FROM raw_inputs WHERE source_id = ? AND external_id = ?", [source_id, event["id"]])
    if raw is not None:  # made before and tried again, and maybe read there in between
        if item.id not in made_by(conn, raw["id"]):
            tie_new(conn, raw["id"], item, event, now_utc, user_id)
        saved(conn, source_id, event["id"], event, now_utc, item.id or 0, own(item))
        return
    text, digest = event_digest(event)
    made = conn.execute(
        "INSERT INTO raw_inputs (user_id, source_id, external_id, received_utc, content_hash, title, content, status) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, 'extracted')",
        [user_id, source_id, event["id"], format_utc(now_utc), digest, (event.get("summary") or "").strip(), text],
    ).lastrowid
    tie_new(conn, made or 0, item, event, now_utc, user_id)


def made_by(conn: sqlite3.Connection, raw_id: int) -> set[int]:
    """The items an input's accepted suggestions are of."""
    of = "SELECT item_id FROM suggestions WHERE raw_input_id = ? AND status = 'accepted' AND item_id IS NOT NULL"
    return {r["item_id"] for r in rows(conn, of, [raw_id])}


def tie_new(
    conn: sqlite3.Connection, raw_id: int, item: Item, event: dict[str, Any], now_utc: int, user_id: int
) -> None:
    """The accepted suggestion that ties a new event's input to its item. What a reading in between made of it, a copy
    of what you had, no longer is one (24 Dec, the audit: the event was tied to nothing, so its next change made a
    second one, and a delete never reached it)."""
    if made_by(conn, raw_id):
        return  # that reading made another event of it here: which is whose can't be told
    copy = "status IN ('pending', 'superseded') AND command = 'add'"
    conn.execute(f"UPDATE suggestions SET status = 'superseded', duplicate_of = NULL WHERE raw_input_id = ? AND {copy}",
                 [raw_id])  # fmt: skip
    fields = own(item) | {"when": "fixed", "times": times_in(event_digest(event)[0])}
    fields |= {"blocks_time": False} if "date" in (event.get("start") or {}) else {}  # a whole day takes no time
    now = format_utc(now_utc)
    conn.execute(
        "INSERT INTO suggestions (id, user_id, raw_input_id, command, input, status, created_utc, decided_utc, "
        "item_id) VALUES (?, ?, ?, 'add', ?, 'accepted', ?, ?, ?)",
        [number_for(conn, "suggestions", {}), user_id, raw_id, json.dumps(fields), now, now, item.id],
    )


IN_GOOGLE = {"title": "summary", "location": "location", "alert_min": "reminders"}


def own(item: Item) -> dict[str, Any]:
    """What an event has, besides its times, that its calendar keeps too (lastread.FIELDS)."""
    return {"title": item.title, "location": item.location or None, "alert_min": item.alert_min}


def saved(
    conn: sqlite3.Connection,
    source_id: int,
    event_id: str,
    event: dict[str, Any],
    now_utc: int,
    item_id: int,
    sent: dict[str, Any],
    times: bool = True,
) -> None:
    """A save reached the calendar, which has the event as `event` now: what the save sent (its times, and these of
    its title, place and alert) is what Friday last read of it, so the next reading finds nothing new in that. Anything
    else that changed there meanwhile isn't kept as read, so the next reading finds it (23 Dec, the last audit's: a
    place changed there just before you moved the event here was never seen)."""
    raw = one(conn, "SELECT id, content FROM raw_inputs WHERE source_id = ? AND external_id = ?", [source_id, event_id])
    if raw is None:
        return
    known = as_known(raw["content"], event, sent, times)
    text, digest = event_digest(known)
    if kept := beside(event, known.get("recurrence")):  # with it, not compared
        text = json.dumps(json.loads(text) | kept, sort_keys=True)
    conn.execute(
        "UPDATE raw_inputs SET external_id = ?, content = ?, content_hash = ?, title = ?, received_utc = ?, "
        "status = 'extracted' WHERE id = ?",
        [event["id"], text, digest, (known.get("summary") or "").strip(), format_utc(now_utc), raw["id"]],
    )
    now_has(conn, item_id, sent | ({"times": times_in(text)} if times else {}))
    settle_waiting(conn, raw["id"], item_id, {*sent, *(("start", "end") if times else ())})


def settle_waiting(conn: sqlite3.Connection, raw_id: int, item_id: int, sent: set[str]) -> None:
    """A change of its calendar's still waiting in the Inbox, of what a save just set there: the calendar no longer
    says that, so it's no longer asked (24 Dec, the audit: 4pm was still offered after 11am was saved over it)."""
    waiting = "SELECT id, input FROM suggestions WHERE raw_input_id = ? AND status = 'pending' AND command = 'edit'"
    named = (last_read(conn, item_id) or {}).get("title")
    for s in rows(conn, waiting, [raw_id]) if sent else []:
        fields = json.loads(s["input"] or "{}")
        left = {k: v for k, v in fields.items() if k not in sent}
        if fields.get("id") != item_id or left == fields:
            continue
        if set(left) & {"start", "location"} or left.get("title", named) != named:  # still asked, by its name
            conn.execute(
                "UPDATE suggestions SET input = ? WHERE id = ?", [json.dumps({"title": named} | left), s["id"]]
            )
        else:
            conn.execute("UPDATE suggestions SET status = 'superseded' WHERE id = ?", [s["id"]])


def as_known(content: str | None, event: dict[str, Any], sent: dict[str, Any], times: bool) -> dict[str, Any]:
    """The event as Friday last read it, with what a save sent as the calendar has it now."""
    try:
        known = dict(json.loads(content or ""))
        known["start"], known["summary"]  # an event's, not an older kind of record
    except (KeyError, TypeError, ValueError):
        return event
    parts = [*(("start", "end") if times else ()), *(IN_GOOGLE[f] for f in sent if f != "alert_min")]
    return known | {part: event.get(part) or known[part] if part != "location" else event.get(part) for part in parts}


def event_digest(event: dict[str, Any]) -> tuple[str, str]:
    """An event's text and hash exactly as `ics.google_event` makes them, so the next sync finds it unchanged."""
    summary = (event.get("summary") or "").strip() or "Busy"
    location = (event.get("location") or "").strip()
    text = json.dumps(
        {"summary": summary, "start": event.get("start", {}), "end": event.get("end", {})}
        | ({"location": location} if location else {})
        | ({"free": True} if event.get("free") or event.get("transparency") == "transparent" else {}),
        sort_keys=True,
    )
    return text, hashlib.sha256(text.encode()).hexdigest()
