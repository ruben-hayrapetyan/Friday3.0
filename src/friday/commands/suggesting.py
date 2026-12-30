"""Suggestions from what sources bring in (DESIGN §22.1): an input is stored once and suggested again only when it
changes; a change to what an earlier one made is an edit, one that vanished a drop; a likely duplicate is marked;
a trusted source's fixed events, and a repeat you imported, go in without asking."""

import contextlib
import hashlib
import json
import logging
import sqlite3
from collections.abc import Callable
from typing import Any

from friday.commands import changed_there, copies, duplicates, feeds, sizes, taken_off
from friday.commands.inbox import record_spend, spend, with_end
from friday.commands.lastread import (
    input_moment,
    keep_times,
    keep_what_it_has,
    last_read,
    now_has,
    same_event,
    times_kept,
)
from friday.commands.registry import run
from friday.core.db import one, rows
from friday.core.items import FieldError
from friday.core.numbers import number_for
from friday.core.plain import kept, plain
from friday.core.settings import minutes_of
from friday.core.time import format_local, format_utc, parse_local, parse_utc, planning_date, to_local, to_utc
from friday.ingest import llm, sort
from friday.ingest.ics import Found, Proposed, content_hash, told
from friday.planner.elsewhere import on_another, places
from friday.planner.store import another_ai, load_settings

log = logging.getLogger("friday.sync")


def take(
    conn: sqlite3.Connection,
    source: dict,
    read: Callable[[], list[Found]],
    settings: dict,
    now_utc: int,
    user_id: int,
    until: int | None,
    client: Any | None = None,
    since: int | None = None,
) -> int:
    """Read a source and suggest from what is new or changed (calendar events sorted by the small model when it
    can), and from what is gone (§22.1). A calendar read in a window passes its `since` and `until`.

    A reading takes minutes at first, and things happen meanwhile (23 Dec, the audit): a source switched off is read
    no further, one event that fails leaves the rest to come in and is tried again at the next reading, and only what
    Friday had when the reading began can be gone from it."""
    if not is_on(conn, source["id"]):
        return 0
    known = {r["id"]: r["external_id"] for r in rows(conn, INPUTS, [source["id"]])}
    try:
        found = read()
    except Exception as error:  # a bad feed mustn't stop the others; it shows in Settings and, repeated, a banner
        conn.execute(
            "UPDATE sources SET last_error = ?, failures = failures + 1, last_sync_utc = ? WHERE id = ?",
            [
                kept(error, "The calendar link" if source["kind"] == "ics" else str(source["name"])),
                format_utc(now_utc),
                source["id"],
            ],  # fmt: skip
        )
        return 0
    conn.execute(
        "UPDATE sources SET last_error = NULL, failures = 0, last_sync_utc = ? WHERE id = ?",
        [format_utc(now_utc), source["id"]],
    )
    keep_alerts(conn, source["id"], found)
    made, deleted = 0, taken_off.on_their_way_out(conn, source["id"], user_id)
    fresh = [(raw_id, f) for f in found if f.external_id not in deleted
             and (raw_id := store(conn, source["id"], f, now_utc, user_id)) is not None]  # fmt: skip
    sorted_by = sort_fresh(conn, source, [f for _, f in fresh], settings, now_utc, user_id, client)
    trusted, name = bool(source["trusted"]), source["name"]
    for raw_id, f in fresh:
        if not is_on(conn, source["id"]):
            return made
        try:
            picked = sorted_by.get(sort_key(f))
            proposals = sized(f.as_kind(picked.kind, picked.title), picked.minutes) if picked else f.proposals
            if picked and picked.skip:
                proposals = []  # your notes say it needs nothing from you
            proposals = proposals + all_day_left_out(conn, raw_id, f, now_utc, until)
            made += suggest(conn, settings, now_utc, user_id, raw_id, proposals, trusted, name)
        except Exception:  # it stays 'new', so the next reading takes it up again
            log.exception("%s: one of its events couldn't be taken in", name)
            continue
        conn.execute("UPDATE raw_inputs SET status = 'extracted' WHERE id = ?", [raw_id])
    if not is_on(conn, source["id"]):
        return made
    made += gone(conn, source, {f.external_id for f in found}, settings, now_utc, user_id, until, since, known)
    duplicates.set_aside_waiting(conn, settings, user_id, now_utc, write_raw(conn))
    return made


INPUTS = "SELECT id, external_id, content FROM raw_inputs WHERE source_id = ? AND status != 'ignored'"


def is_on(conn: sqlite3.Connection, source_id: int) -> bool:
    """Whether Friday still reads it: you may have switched it off since the sync began."""
    found = one(conn, "SELECT enabled FROM sources WHERE id = ?", [source_id])
    return found is not None and bool(found["enabled"])


def write_raw(conn: sqlite3.Connection) -> duplicates.Write:
    """A suggestion's fields written as the sync writes, outside any command."""

    def write(suggestion_id: int, fields: dict[str, Any]) -> None:
        sets = ", ".join(f"{k} = ?" for k in fields)
        for table in ("suggestions", "cards"):  # another device's, where it isn't one of this one's (commands/asked.py)
            if conn.execute(f"UPDATE {table} SET {sets} WHERE id = ?", [*fields.values(), suggestion_id]).rowcount:
                return

    return write


def sized(proposals: list[Proposed], minutes: int | None) -> list[Proposed]:
    """Work due by a time gets the length your notes give; exam prep and events keep theirs."""
    for p in proposals:
        if minutes and not p.fixed and p.input.get("preset") != "Exam prep":
            p.input["duration_min"] = minutes
    return proposals


SORT_BATCH = 50  # events per call: well within the small model's reply


def sort_key(f: Found) -> str:
    """A repeating event is sorted once, for all its instances."""
    return (f.event.series if f.event and f.event.series else None) or f.external_id


def sort_fresh(
    conn: sqlite3.Connection,
    source: dict,
    fresh: list[Found],
    settings: dict,
    now_utc: int,
    user_id: int,
    client: Any | None,
) -> dict[str, sort.Sorted]:
    """New events' kinds and titles from the small model, by `sort_key`; empty (so the rules stand) when the
    calendar names its own kind, there is no key, today's budget is spent, or the call fails (said on the source)."""
    events = {sort_key(f): f.event for f in fresh if f.event is not None}
    if not events or json.loads(source["config"] or "{}").get("kind"):
        return {}
    asked = load_settings(conn, user_id)["llm"]  # the AI as you have it now: reading a calendar takes a while
    client = client or llm.client(asked)
    budget, today = (
        asked,
        planning_date(now_utc, settings["time"].timezone, minutes_of(settings["time"].day_start)),
    )
    kinds = {name: p.when == "fixed" for name, p in settings["presets"].items()}
    out: dict[str, sort.Sorted] = {}
    items = list(events.items())
    for at in range(0, len(items), SORT_BATCH):
        used = spend(conn, user_id, today.isoformat())
        if client is None or used["calls"] >= budget.daily_calls or used["tokens"] >= budget.daily_tokens:
            break
        if another_ai(conn, asked, user_id):
            break
        try:
            found, tokens = sort.sort_events(
                client, budget.small_model, items[at : at + SORT_BATCH], source["name"], kinds, today, settings["notes"]
            )
        except Exception as error:  # the rules stand; the source says why
            why = f"Friday's own rules sorted these, as the AI couldn't: {plain(error, 'The AI')}"[:300]
            conn.execute("UPDATE sources SET last_error = ? WHERE id = ?", [why, source["id"]])
            break
        record_spend(conn, user_id, today.isoformat(), tokens)
        out |= found
    return out


def gone(
    conn: sqlite3.Connection,
    source: dict,
    seen: set[str],
    settings: dict,
    now_utc: int,
    user_id: int,
    until: int | None,
    since: int | None = None,
    known: dict[int, str] | None = None,
) -> int:
    """Inputs the source no longer has (cancelled, declined, deleted): their pending suggestions are withdrawn, and an
    item they made that is still ahead (before `until`, for a calendar read in a window) is suggested dropped, unless
    another of your calendars has it too, or this one has it under another id now ("this and following" changed
    there): then it's that copy's from now on (commands/copies.py). One that another device of yours has on a
    calendar this one doesn't read was moved there: this one lets go of it. `known`: the inputs Friday had when the
    reading began; one made or moved since isn't in it, and isn't gone. Gone means missing from what was read: an
    event that ended before the window's `since` was only left out by the window, and stays as it is (5 Dec:
    Thursday's "HW13 due", out of a window from Friday, dropped the to-do the user had moved to Sunday); so was one
    that starts at `until` or later, which is looked at once its week is read (24 Dec, the audit: one made here for
    February and deleted there stayed for good). One you've just said is to be in Friday alone, and that hasn't been
    taken off there yet, is gone from it all the same, but stays in your week (26 Dec). Each is done with on its own,
    and only then: Friday quit, or one that fails, leaves the rest to the next reading."""
    made = 0
    tz = settings["time"].timezone
    alone = taken_off.off_to_friday(conn, source["id"], user_id)
    missing = [
        r["id"]
        for r in rows(conn, INPUTS, [source["id"]])
        if r["external_id"] not in seen
        and (known is None or known.get(r["id"]) == r["external_id"])
        and (since is None or (ended := input_moment(r["content"], "end", tz)) is None or ended > since)
        and (until is None or (starts := input_moment(r["content"], "start", tz)) is None or starts < until)
    ]
    for raw_id in missing:
        conn.execute(
            "UPDATE suggestions SET status = 'superseded' WHERE raw_input_id = ? AND status = 'pending'", [raw_id]
        )
    for raw_id in missing:
        try:
            # Everything it made that's still ahead: an exam and the prep you accepted for it go together.
            items = made_items(conn, raw_id, now_utc)
            copy = next((c for i in items if (c := copies.other_copy(conn, i["id"], gone=missing))), None)
            if copy is not None:
                made += hand_over(conn, settings, now_utc, user_id, raw_id, [i["id"] for i in items], copy)
            elif moved := [i["id"] for i in items if on_another(conn, user_id, i["id"])]:
                for item_id in moved:
                    copies.let_go_of(conn, item_id, raw_id)
            elif (drops := ahead_drops(items, now_utc, until)) and raw_id not in alone:
                trusted = bool(source["trusted"])
                made += suggest(conn, settings, now_utc, user_id, raw_id, drops, trusted, source["name"])
        except Exception:
            log.exception("%s: one of the events gone from it couldn't be taken out", source["name"])
            continue
        conn.execute("UPDATE raw_inputs SET status = 'ignored' WHERE id = ?", [raw_id])
    return made


def hand_over(
    conn: sqlite3.Connection,
    settings: dict,
    now_utc: int,
    user_id: int,
    lost: int,
    items: list[int],
    copy: dict[str, Any],
) -> int:
    """What a calendar let go of (its input `lost`), read from its other copy from now on, exam and prep together; and
    the event takes what that copy says differently (its time, place and name, as a change in the calendar does; the
    repeat it's one of). What you changed here stays, unless the calendar changed that too."""
    event, tz = copy["duplicate_of"] or copy["item_id"], settings["time"].timezone
    before, kept_times = copies.calendars_repeat(conn, event), times_kept(conn, event)
    said = changed_there.on_your_clock(conn, user_id, json.loads(copy["input"]), copy["created_utc"], tz)
    fields = changed_there.only_changed(conn, user_id, lost, event, said, tz)
    for item_id in items:
        copies.tie(conn, item_id, copy["raw_input_id"], write_raw(conn))
    if copy["status"] == "accepted":
        return 0  # it was that one's already
    if kept_times is not None:  # until that copy's are taken, those are the ones you have from a calendar
        now_has(conn, event, {"times": kept_times})
    repeat = copy["batch"] if (copy["batch"] or "").startswith("repeat:") else None
    if before and before != repeat:
        conn.execute("UPDATE items SET series_id = NULL, occurrence_date = NULL, occurrence_n = NULL WHERE id = ?",
                     [event])  # fmt: skip
    follows = bool(copy["trusted"] or before)  # one you're not asked about: its calendar's say, or its repeat's
    joins = repeat if follows and repeat != before else None
    if "alert_min" in said:
        keep_alert(conn, event, said["alert_min"], copy["raw_input_id"])
    if not joins and not duplicates.real_changes(conn, event, fields, settings):
        return 0
    asked = {"id": event, "title": said["title"]} | fields
    change = propose(conn, user_id, now_utc, copy["raw_input_id"], "edit", asked, batch=joins,
                     quotes=json.loads(copy["quotes"] or "{}"), confidence=copy["confidence"])  # fmt: skip
    if follows:
        accept_trusted(conn, now_utc, user_id, change, copy["name"])
    return 1


def arrived(conn: sqlite3.Connection, settings: dict, now_utc: int, user_id: int, item_id: int) -> int:
    """A copy of an event you have was just set aside, and the event's own is gone from its calendar already (moved
    here from one read before this): it's this copy's, and "it's gone: drop it?" is withdrawn."""
    lost = rows(
        conn,
        f"SELECT DISTINCT r.id FROM {copies.ON_CALENDARS} WHERE s.item_id = ? AND s.status = 'accepted' "
        "AND s.command != 'drop' AND r.status = 'ignored'",
        [item_id],
    )
    copy = copies.other_copy(conn, item_id)
    if not lost or copy is None or copy["status"] == "accepted":
        return 0
    items = {item_id: None} | {i["id"]: None for r in lost for i in made_items(conn, r["id"], now_utc)}
    for r in lost:
        conn.execute(
            "UPDATE suggestions SET status = 'superseded' WHERE raw_input_id = ? AND status = 'pending'", [r["id"]]
        )
    return hand_over(conn, settings, now_utc, user_id, lost[-1]["id"], list(items), copy)


def ahead_drops(made: list[dict[str, Any]], now_utc: int, until: int | None) -> list[Proposed]:
    """Drops for what an input made that is still ahead (and before `until`, for a calendar read in a window)."""
    drops, seen_ids = [], set()
    for item in made:
        when = item["start_utc"] or item["due_utc"]
        if item["id"] in seen_ids or not when or not now_utc <= parse_utc(when):
            continue
        if until is not None and parse_utc(when) >= until:
            continue
        seen_ids.add(item["id"])
        drops.append(Proposed("drop", {"id": item["id"], "title": item["title"]}, fixed=True))
    return drops


def all_day_left_out(
    conn: sqlite3.Connection, raw_id: int, f: Found, now_utc: int, until: int | None
) -> list[Proposed]:
    """An event made all-day in its calendar while you leave all-day events out goes, as if deleted there (C68's
    open list, 9 Nov: a 9-to-5 offsite made all-day in Google stayed 9 to 5 in Friday, busy). Its exam prep stays,
    read again; made timed again, it comes back."""
    if f.event is None or f.read is None or f.event.start is not None or f.read.all_day:
        return []
    events = [m for m in made_items(conn, raw_id, now_utc) if m["start_utc"] and m["preset"] != "Exam prep"]
    held = [m for m in events if (c := copies.other_copy(conn, m["id"])) and c["raw_input_id"] != raw_id]
    return ahead_drops([m for m in events if m not in held], now_utc, until)


def keep_alerts(conn: sqlite3.Connection, source_id: int, found: list[Found]) -> None:
    """Each event's alert as its calendar has it now, kept on what Friday made of it, quietly (21 Dec, approved:
    UI/goals-4-2/notifications.html, "one from your calendars keeps the alert it has there"): a changed alert isn't a
    change to decide, so it's never asked about. Only when the calendar's changed since Friday last read it (kept on
    lastread), so one you changed here isn't put back before it goes there."""
    for f in found:
        if f.event is None:
            continue
        for raw in rows(
            conn, "SELECT id FROM raw_inputs WHERE source_id = ? AND external_id = ?", [source_id, f.external_id]
        ):
            for item in made_items(conn, raw["id"]):
                keep_alert(conn, item["id"], f.event.alert_min, raw["id"])


def keep_alert(conn: sqlite3.Connection, item_id: int, alert: int | None, raw_id: int) -> None:
    read = last_read(conn, item_id)
    if read is None or read.get("alert_min", -1) == alert:
        return  # the calendar's hasn't changed: one you changed here waits to go there (realerted)
    first = copies.other_copy(conn, item_id)
    if first is not None and first["raw_input_id"] != raw_id:
        # on two calendars, the alert is the one's it's read from (24 Dec, the audit: with "none" on one and 10 minutes
        # on the other it changed with each calendar read, and yours was lost)
        return
    conn.execute("UPDATE items SET alert_min = ? WHERE id = ? AND when_kind = 'fixed'", [alert, item_id])
    now_has(conn, item_id, {"alert_min": alert})


def made_item(conn: sqlite3.Connection, raw_id: int) -> dict[str, Any] | None:
    """The open item an accepted suggestion from this input made or changed."""
    found = made_items(conn, raw_id)
    return found[0] if found else None


def made_items(
    conn: sqlite3.Connection, raw_id: int, now_utc: int | None = None, status: str = "todo"
) -> list[dict[str, Any]]:
    """What the input made, or found already there: one set aside as the same as an item you had is that item, so
    the calendar moving its copy moves it (audit, 8 Nov: a second Dentist was added, the first kept). A repeat it made
    whole (a calendar link's) stands by its next time from `now_utc`: the first one's day passes, or you skip it, and
    the repeat was then made a second time, or stayed when the link dropped it (23 Dec)."""
    found = rows(
        conn,
        "SELECT i.id, i.title, i.preset, i.start_utc, i.due_utc, i.status, i.series_id, "
        "json_extract(s.input, '$.every') IS NOT NULL AS repeats FROM suggestions s "
        "JOIN items i ON i.id = CASE WHEN s.status = 'accepted' THEN s.item_id ELSE s.duplicate_of END "
        "WHERE s.raw_input_id = ? "
        "AND (s.status = 'accepted' OR (s.status = 'superseded' AND s.duplicate_of IS NOT NULL)) ORDER BY s.id DESC",
        [raw_id],
    )
    whole = {i["series_id"] for i in found if i["repeats"] and i["series_id"] is not None}
    if now_utc is not None and whole:
        found = [feeds.next_time(conn, i, now_utc) if i["series_id"] in whole else i for i in found]
    return [i for i in found if i["status"] == status]


def same_kind(made: list[dict[str, Any]], fields: dict[str, Any]) -> dict[str, Any] | None:
    """What an earlier read of the input made that this proposal changes: an exam's prep never edits the exam."""
    prep = fields.get("preset") == "Exam prep"
    return next((m for m in made if (m["preset"] == "Exam prep") == prep), None)


def store(conn: sqlite3.Connection, source_id: int, f: Found, now_utc: int, user_id: int) -> int | None:
    """Keep a raw input, and the size a link's description says (24 Dec, change 7); returns its id when it is new or
    changed, None when it was seen as it is. One kept but not yet read (Friday quit in the middle, or its write failed)
    is still to read, and keeps when it came (23 Dec, the audit: quit during a new calendar's first reading, the rest of
    its events never came in)."""
    seen = one(
        conn,
        "SELECT id, content_hash, content, counted, status FROM raw_inputs WHERE source_id = ? AND external_id = ?",
        [source_id, f.external_id],
    )
    if seen and f.size is not None and f.size != (sizes.kept(seen["counted"]).size or {}):
        sizes.keep_size(conn, seen["id"], f.size)
    if seen and f.event is not None:
        keep_what_it_has(conn, seen, f.text)
    if seen and seen["content_hash"] == f.content_hash and seen["status"] != "ignored":
        if f.size is not None and told(seen["content"]) > told(f.text):  # kept before 24 Dec, with its description
            conn.execute("UPDATE raw_inputs SET content = ? WHERE id = ?", [f.text, seen["id"]])
        return int(seen["id"]) if seen["status"] == "new" else None
    if seen and seen["status"] == "extracted" and only_restamped(conn, seen, f):
        conn.execute(
            "UPDATE raw_inputs SET content = ?, content_hash = ? WHERE id = ?", [f.text, f.content_hash, seen["id"]]
        )
        return None
    # written another way; one whose hash was emptied is to be read again though it says the same
    if seen and seen["status"] == "extracted" and seen["content_hash"] and same_event(seen["content"], f.text):
        conn.execute(
            "UPDATE raw_inputs SET content = ?, content_hash = ? WHERE id = ?", [f.text, f.content_hash, seen["id"]]
        )
        return None
    if seen:
        keep_times(conn, seen["id"])  # those you took from it, as its new ones may wait in the Inbox (lastread.py)
        conn.execute(
            "UPDATE raw_inputs SET content = ?, content_hash = ?, title = ?, received_utc = ?, status = 'new' "
            "WHERE id = ?",
            [f.text, f.content_hash, f.title, format_utc(now_utc), seen["id"]],
        )
        return int(seen["id"])
    cursor = conn.execute(
        "INSERT INTO raw_inputs (user_id, source_id, external_id, received_utc, content_hash, title, content) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        [user_id, source_id, f.external_id, format_utc(now_utc), f.content_hash, f.title, f.text],
    )
    raw_id = int(cursor.lastrowid or 0)
    if f.size:
        sizes.keep_size(conn, raw_id, f.size)
    return raw_id


def only_restamped(conn: sqlite3.Connection, seen: dict[str, Any], f: Found) -> bool:
    """A link's event kept by a Friday from before the stamps of each download were left out of what's compared
    (`ics.content_hash`), and the same but for them: nothing new. Except a repeat that Friday didn't read as one then
    (begun before it was read, all day, or in another time zone): that's read once more."""
    text = seen["content"] or ""
    kept_the_old_way = seen["content_hash"] == hashlib.sha256(text.encode()).hexdigest()
    if not kept_the_old_way or content_hash(text) != f.content_hash:
        return False
    if f.event is None or not f.event.every:
        return True
    said = [json.loads(r["input"] or "{}") for r in rows(
        conn, "SELECT input FROM suggestions WHERE raw_input_id = ?", [seen["id"]])]  # fmt: skip
    return any(s.get("every") and s.get("zone") == f.event.zone for s in said)


def suggest(
    conn: sqlite3.Connection,
    settings: dict,
    now_utc: int,
    user_id: int,
    raw_id: int,
    proposals: list[Proposed],
    trusted: bool,
    source: str,
    batch: str | None = None,
    late_ok_min: int = 0,
) -> int:
    """Suggestions from one input: a change to what an earlier one made is an edit; a likely duplicate is marked;
    a trusted source's fixed events are accepted at once. `late_ok_min`: how long overdue a new to-do may be and
    still come in (a to-do app's open task is still yours to do; a feed's missed deadline isn't)."""
    tz = settings["time"].timezone
    calendar = copies.is_calendar(conn, raw_id)
    if calendar:
        copies.back_on_it(conn, raw_id)
    made_before = made_items(conn, raw_id, now_utc)
    conn.execute("UPDATE suggestions SET status = 'superseded' WHERE raw_input_id = ? AND status = 'pending'", [raw_id])
    found: list[duplicates.Candidate] | None = None
    refused: list[duplicates.Candidate] | None = None

    def mine() -> list[duplicates.Candidate]:
        nonlocal found
        if found is None:
            found = duplicates.candidates(conn, settings, user_id, now_utc)
        return found

    def turned_down() -> list[duplicates.Candidate]:
        nonlocal refused
        if refused is None:
            refused = duplicates.turned_down(conn, settings, user_id, now_utc)
        return refused

    made = 0
    for p in proposals:
        command, fields = p.command, dict(p.input)
        earlier = same_kind(made_before, fields)
        # a repeat that began before today is proposed at its next time (23 Dec, the audit: a term's classes, from a
        # link pasted mid-term, never came in, as their first time was over)
        upcoming = feeds.coming(fields, tz, now_utc) if command == "add" else fields
        if command == "add" and not earlier and (upcoming is None or over(upcoming, tz, now_utc - late_ok_min)):
            continue  # an assignment due last week, read today, is nothing to do now
        fields = upcoming or fields
        if command == "add" and not earlier and not p.fixed and twin_suggested(conn, raw_id):
            continue  # the same event on another of your calendars already made this task
        if command == "add":
            fields = addable(fields, settings["presets"])
        if calendar and command == "add" and p.fixed and not earlier and (
            have_it := copies.there_already(conn, raw_id, user_id)
        ) is not None:  # fmt: skip
            made += from_here_too(conn, settings, now_utc, user_id, raw_id, have_it, p, fields, trusted, source)
            continue
        if earlier and command == "add":
            fields, named = feeds.news(conn, raw_id, fields, tz, now_utc), {"title": fields["title"]}
            if calendar:  # only what the calendar changed: the rest is yours (commands/changed_there.py)
                fields = changed_there.only_changed(conn, user_id, raw_id, earlier["id"], fields, tz)
            changes = duplicates.real_changes(conn, earlier["id"], fields, settings)
            if not changes:  # the calendar's copy says what you have, in other capitals or a minute apart
                if calendar and fields:
                    changed_there.keep_said(conn, raw_id, earlier["id"], fields, tz)
                continue
            if feeds.said_no(conn, raw_id, changes):
                continue  # asked before, and you said no (23 Dec, the audit: it came back at every reading)
            fields = named | fields  # asked about by its name
            command, fields = "edit", {"id": earlier["id"]} | fields
        group = batch or (f"repeat:{p.series}" if p.series and command == "add" else None)
        said = said_of_series(conn, group, fields.get("start") or fields.get("due")) if group and p.series else None
        # What you have already is set aside, not asked (commands/duplicates.py). An instance of a repeating event is
        # checked against your events too, which only match within half an hour, so never its neighbors (29 Oct: a
        # club's weekly practice from a second calendar was asked about though every Saturday was on yours); a
        # repeating task isn't, as a task due within a day of yours counts and a daily one has neighbors a day apart.
        # Only events you still have: a repeat switched off and on again brings back the times it took away.
        repeat_task = p.series and not duplicates.is_event(fields, settings)
        # Nor one that left with its calendar: on a calendar again, it comes back (commands/copies.py).
        have = duplicates.yours(mine(), calendar, bool(p.series)) if command == "add" and not repeat_task else []
        if calendar and have and (theirs := copies.soon_one(conn, raw_id, user_id)):
            have = [c for c in have if c.id not in theirs]
        same = duplicates.duplicate_of(fields, settings, have)
        if calendar and command == "add" and p.fixed:  # the very event, from another calendar: whatever it's called
            same = duplicates.same_event(conn, raw_id, have) or same
        duplicate = same.item_id if same is not None else None
        aside = same is not None and not same.update
        # what you turned down lately isn't asked again, from this source or another (23 Nov)
        said_no = (
            command == "add"
            and same is None
            and not p.series
            and bool(duplicates.duplicate_of(fields, settings, turned_down()))
        )
        # its own item back, gone from this source before: a trusted one's drop wasn't asked, so neither is this
        back = calendar and command == "add" and bool(copies.left_from(conn, raw_id, copies.leavers(conn, user_id)))
        status = "rejected" if said == "rejected" or said_no else "superseded" if aside else "pending"
        suggestion_id = propose(
            conn, user_id, now_utc, raw_id, command, fields, group, p.quotes, p.confidence, duplicate, status
        )  # fmt: skip (rejected: kept, so switching the repeat on finds it)
        made += said != "rejected" and not aside
        imported = earlier is not None and command != "add" and follows_calendar(conn, earlier["id"])
        if not aside and ((trusted and (p.fixed or back)) or said == "accepted" or imported):
            accept_trusted(conn, now_utc, user_id, suggestion_id, source)
            if back:  # with the prep that went with it: this input's again, or the item's you have
                made_before, found = made_items(conn, raw_id, now_utc), None
        elif aside and calendar and same is not None and same.open:
            made += arrived(conn, settings, now_utc, user_id, same.item_id)
    return made


def from_here_too(
    conn: sqlite3.Connection,
    settings: dict,
    now_utc: int,
    user_id: int,
    raw_id: int,
    item: dict[str, Any],
    p: Proposed,
    fields: dict[str, Any],
    trusted: bool,
    source: str,
) -> int:
    """An event another device of yours has from this calendar, read here now (25 Dec, change 1: a second computer on
    one Google account): it's that one, and read from here too. What the calendar says otherwise is newer than what
    this device has heard of it, unless a change made in Friday is still on its way there, or never goes there (a
    calendar shared with you to look at), or this one had it all along and another took it off its calendar and put it
    here: the device that has it from before knows which of them changed, and sends what it hadn't heard."""
    at = places(conn, user_id, item["id"]).get(item["id"])
    waits = one(conn, "SELECT 1 FROM event_writes WHERE item_id = ? AND done_utc IS NULL", [item["id"]]) is not None
    waits = waits or (at is not None and at.calendar is not None and not at.calendar.saves)
    waits = waits or copies.made_from_yours(conn, item["id"])
    said = {k: v for k, v in fields.items() if k not in changed_there.NOT_THERES}
    changes = duplicates.real_changes(conn, item["id"], said, settings)
    news = bool(changes) and not waits and item["status"] == "todo"
    known = fields | (as_known(item, settings["time"].timezone) if news else {})  # so a new name there is one
    tied = propose(conn, user_id, now_utc, raw_id, "add", known, f"repeat:{p.series}" if p.series else None, p.quotes,
                   p.confidence, status="accepted")  # fmt: skip
    conn.execute("UPDATE suggestions SET item_id = ?, decided_utc = ? WHERE id = ?",
                 [item["id"], format_utc(now_utc), tied])  # fmt: skip
    if not news:
        return 0
    asked = {"id": item["id"], "title": fields["title"]} | changes
    change = propose(conn, user_id, now_utc, raw_id, "edit", asked, quotes=p.quotes, confidence=p.confidence)
    if trusted:
        accept_trusted(conn, now_utc, user_id, change, source)
    return 1


def as_known(item: dict[str, Any], tz: str) -> dict[str, Any]:
    """An event as this device has heard of it, as a reading of its calendar says one."""
    times = {k: format_local(to_local(parse_utc(item[f"{k}_utc"]), tz)) for k in ("start", "end") if item[f"{k}_utc"]}
    return {"title": item["title"], "location": item["location"], **times}


def propose(
    conn: sqlite3.Connection,
    user_id: int,
    now_utc: int,
    raw_id: int,
    command: str,
    fields: dict[str, Any],
    batch: str | None = None,
    quotes: dict[str, str] | None = None,
    confidence: float = 1.0,
    duplicate: int | None = None,
    status: str = "pending",
) -> int:
    cursor = conn.execute(
        "INSERT INTO suggestions (id, user_id, raw_input_id, batch, command, input, quotes, confidence, duplicate_of, "
        "created_utc, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [number_for(conn, "suggestions", {}), user_id, raw_id, batch, command, json.dumps(fields),
         json.dumps(quotes or {}), confidence, duplicate, format_utc(now_utc), status],
    )  # fmt: skip
    return int(cursor.lastrowid or 0)


def twin_suggested(conn: sqlite3.Connection, raw_id: int) -> bool:
    """The same calendar event, read from another of your calendars (the Mac's copy of a Google one), already
    suggested this task."""
    mine = one(conn, "SELECT source_id, external_id FROM raw_inputs WHERE id = ?", [raw_id])
    if not mine or not mine["external_id"]:
        return False
    key = copies.event_key(mine["external_id"])
    return (
        one(
            conn,
            "SELECT 1 AS yes FROM raw_inputs r JOIN suggestions s ON s.raw_input_id = r.id "
            "WHERE r.source_id != ? AND (r.external_id = ? OR r.external_id LIKE ?) AND s.command = 'add' "
            "AND s.status IN ('pending', 'accepted')",
            [mine["source_id"], key, f"%:{key}"],
        )
        is not None
    )


def addable(fields: dict[str, Any], presets: dict) -> dict[str, Any]:
    """Fields Friday can add as they are: a set-time kind without a time (a meeting still to arrange) is a to-do,
    and deadline work without a due date is soft, rather than a suggestion that fails when you accept it."""
    preset = presets.get(fields.get("preset"))
    if preset is None:
        return fields
    if preset.when == "fixed" and fields.get("start") and not fields.get("end"):
        return with_end(fields, presets)  # shown in the inbox with the end it'll have, to change before you accept
    if preset.when == "fixed" and not fields.get("start"):
        rest = {k: v for k, v in fields.items() if k not in ("preset", "end", "blocks_time")}
        return rest | ({"preset": "Errand"} if "Errand" in presets else {})
    if preset.firmness == "hard" and not fields.get("due") and not fields.get("firmness"):
        return fields | {"firmness": "none"}
    return fields


def over(fields: dict[str, Any], tz: str, now_utc: int) -> bool:
    """Already due, or already ended."""
    last = fields.get("due") or fields.get("end") or fields.get("start")
    try:
        return bool(last) and to_utc(parse_local(last), tz) <= now_utc
    except ValueError:  # a time the AI wrote oddly; accepting it says what is wrong
        return False


def said_of_series(conn: sqlite3.Connection, group: str | None, on: str | None = None) -> str | None:
    """What you said to a repeating event: imported in Repeating (its series on: "accepted"; switched off:
    "rejected"), or turned down; it holds for the event's later instances. A time `on` (local) after the stop date
    you gave it in Friday is turned down (`series_end`)."""
    mirror = one(
        conn,
        "SELECT id, user_id, active, ends_on FROM series WHERE external_id = ?",
        ["gcal:" + (group or "").removeprefix("repeat:")],
    )
    if mirror:
        if mirror["ends_on"] and on and on[:10] > mirror["ends_on"]:
            return "rejected"
        # paused with its calendar, which you switched off, not by you: on another of your calendars, it's still a yes
        paused = mirror["id"] in copies.put_away(conn, mirror["user_id"], "series")
        return "accepted" if mirror["active"] or paused else "rejected"
    found = one(
        conn,
        "SELECT status FROM suggestions WHERE batch = ? AND status IN ('accepted', 'rejected') "
        "ORDER BY decided_utc DESC, id DESC LIMIT 1",
        [group],
    )
    return found["status"] if found else None


def follows_calendar(conn: sqlite3.Connection, item_id: int) -> bool:
    """An occurrence of a repeat you imported: the calendar keeps its times, so a move or cancellation applies."""
    return (
        one(
            conn,
            "SELECT 1 AS yes FROM items i JOIN series s ON s.id = i.series_id "
            "WHERE i.id = ? AND s.external_id IS NOT NULL",
            [item_id],
        )
        is not None
    )


def accept_trusted(conn: sqlite3.Connection, now_utc: int, user_id: int, suggestion_id: int, source: str) -> None:
    # If it can't go in (say, a clash with validation), it stays in the inbox for you to look at.
    with contextlib.suppress(FieldError):
        run(
            conn,
            "suggestion_accept",
            {"id": suggestion_id},
            now_utc=now_utc,
            actor=f"sync:{source}",
            user_id=user_id,
            provisional=False,
        )
