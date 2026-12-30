"""Repeats (DESIGN §6.3): series_add, series_edit, series_stop, skip, and materializing occurrences."""

import contextlib
import json
import re
import sqlite3
from calendar import monthrange
from collections.abc import Set
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from typing import Any

from friday.api.commands import (
    Changed,
    Empty,
    ItemRef,
    ItemResult,
    RepeatInput,
    SeriesAddInput,
    SeriesDeleteInput,
    SeriesEditInput,
    SeriesEndInput,
    SeriesOut,
    SeriesRef,
    SeriesSpacingInput,
)
from friday.api.views import SeriesRow
from friday.commands.estimates import decided, fitted_chunk, whose_length
from friday.commands.eventwrites import queue_event_write, writes_to
from friday.commands.fields import (
    all_day_is_free,
    check_parent,
    check_title,
    given_fields,
    insert_item,
    item_out,
    new_item,
    require_item,
    to_item_values,
    update_item,
    with_alert,
)
from friday.commands.places import MAKES_IT, queue
from friday.commands.registry import Ctx, command, query
from friday.commands.taken_off import put_back
from friday.commands.timer import stop_timer
from friday.commands.underway import being_made
from friday.core.dates import day_words, month_day
from friday.core.db import one, rows
from friday.core.items import ITEM_FIELDS, FieldError, Item, amount_units, validate, with_defaults, with_its_most
from friday.core.numbers import as_read
from friday.core.recurrence import (
    OWN_DAY,
    counted_on,
    day_due_on,
    days_shifted,
    describe,
    ending_before,
    last_day,
    local_rule,
    names_days,
    next_occurrence,
    occurrences,
    on_last_days,
    ordinal,
    own_day_of,
    read_repeat,
    rule_days,
    rule_parts,
    skips_at,
    with_end,
    without_own_day,
)
from friday.core.rows import item_to_row
from friday.core.series import Series, make_occurrence, materialize, occurrence_timing
from friday.core.settings import minutes_of
from friday.core.time import (
    all_day_dates,
    clock_time,
    event_local,
    format_local,
    format_utc,
    lasts,
    local_midnight,
    parse_local,
    parse_utc,
    planning_date,
    starts_local,
    to_local,
    to_utc,
)
from friday.planner.elsewhere import ASKED, places
from friday.planner.hidden import hidden_series
from friday.planner.store import area_names, event_link, event_links, kv_get, load_item

TIME_KEYS = ("start_utc", "end_utc", "release_utc", "due_utc")


def rule_from(ctx: Ctx, every: str) -> str:
    words = every.lower().split()
    words = words[words[:1] == ["every"] :]
    if not words:
        raise FieldError("every", "say how it repeats, like `fri` or `2w thu`")
    found = read_repeat(words, 0, ctx.today)
    if found is None:
        raise FieldError("every", f"{every!r} isn't a repeat like `mon,wed` or `2w thu`")
    return found[0]


def create_series(
    ctx: Ctx, given: dict[str, Any], repeat: dict[str, Any], calendar: str | None = None
) -> tuple[int, int]:
    """A series from item fields and a repeat (`every` shorthand or a parsed `rrule`); returns its id and count. A
    repeating event goes to `calendar` ("" keeps it only in Friday), else where new events go, as a one-off does."""
    check_title(given)
    if not given.get("start"):
        given = {k: v for k, v in given.items() if k != "duration_min" or v is not None}
    values = to_item_values(ctx, given) | ({} if given.get("start") else whose_length(given))
    series_id = new_series(ctx, values, repeat)
    if calendar is not None:
        keep_calendar(ctx, series_id, calendar)
    made = materialize_series(ctx, series_id)
    return series_id, made + placed_first(ctx, series_id)


def placed_first(ctx: Ctx, series_id: int) -> int:
    """The event you placed, on a day its repeat leaves out ("every weekday" for a Saturday's): kept beside the
    repeat, as a calendar keeps a repeat's first time (8 Nov: it vanished). Only when a repeat is made from an event:
    a repeat split or moved later starts where its rule does."""
    row = load_series(ctx, series_id)
    series = as_series(row)
    start = parse_local(series.dtstart_local)
    if series.template.get("when") != "fixed" or start.date() < ctx.today:
        return 0
    timing = occurrence_timing(series, start, ctx.tz)
    there = "SELECT 1 AS yes FROM items WHERE series_id = ? AND start_utc = ?"
    if one(ctx.conn, there, [series_id, timing["start_utc"]]):
        return 0
    placed = replace(make_occurrence(series, start, 0, timing), detached=True)
    item_id = insert_item(ctx, with_defaults(placed))
    if not row["external_id"]:
        queue_event_write(ctx, require_item(ctx, item_id), "save", target=calendar_of(ctx, series_id))
    return 1


def calendar_of(ctx: Ctx, series_id: int) -> str | None:
    """The calendar a repeating event made here goes to: the one you named for it ("" for only in Friday), else None
    (where new events go)."""
    return (kv_get(ctx.conn, "series_calendars", {}, ctx.user_id) or {}).get(str(series_id))


def keep_calendar(ctx: Ctx, series_id: int, calendar: str | None) -> None:
    if calendar is None:
        return
    kept = kv_get(ctx.conn, "series_calendars", {}, ctx.user_id) or {}
    ctx.db.upsert(
        "kv",
        {"user_id": ctx.user_id, "key": "series_calendars"},
        {"value": json.dumps(kept | {str(series_id): calendar})},
    )


def forget_calendar(ctx: Ctx, series_id: int) -> None:
    """The calendar named for a repeat, let go with it: the database gives a deleted repeat's number to the next one
    (23 Dec, the audit: a new event that repeats stayed only in Friday, as one deleted before it had)."""
    kept = kv_get(ctx.conn, "series_calendars", {}, ctx.user_id) or {}
    if str(series_id) in kept:
        left = {k: v for k, v in kept.items() if k != str(series_id)}
        ctx.db.update("kv", {"user_id": ctx.user_id, "key": "series_calendars"}, {"value": json.dumps(left)})


def new_series(ctx: Ctx, values: dict[str, Any], repeat: dict[str, Any]) -> int:
    """The series row for item values and a repeat, its occurrences not made yet."""
    values = dict(values)
    if values.get("start_utc"):
        values |= {"when": "fixed", "length_min": length_of(values, repeat.get("zone") or ctx.tz)}
    times = times_of(ctx, values, repeat)
    template = template_of(ctx, values)
    check_parent(ctx, None, template.get("parent_id"))
    series_id = ctx.db.insert(
        "series",
        {
            "template": json.dumps(template),
            **times,
            "per_window": repeat.get("per_window") or 1,
            "created_utc": ctx.now_text,
            "updated_utc": ctx.now_text,
        },
    )
    forget_calendar(ctx, series_id)  # left by one deleted before Friday forgot it with the repeat
    return series_id


def span_of(values: dict[str, Any]) -> tuple[int, int]:
    begins = parse_utc(values["start_utc"])
    return begins, parse_utc(values["end_utc"]) if values.get("end_utc") else begins + 60


def length_of(values: dict[str, Any], zone: str) -> int:
    """How long each time lasts. One that doesn't end after it starts is refused, as an event that happens once is (24
    Dec, the audit: changed on its Inbox card, a repeat was taken with every time ending a week before it began)."""
    begins, ends = span_of(values)
    if ends <= begins:
        raise FieldError("end_utc", "must be after the start")
    return lasts(*span_of(values), zone)


def times_of(ctx: Ctx, values: dict[str, Any], repeat: dict[str, Any]) -> dict[str, Any]:
    """When a repeat of item values happens, as its series keeps it: its rule, its first time, the zone whose clock
    they're on, and a task's window and due counted from there."""
    rule = repeat.get("rrule") or rule_from(ctx, repeat["every"])
    # its times keep their real moment if you move timezone (10 Nov); a calendar link's may be on another's clock
    zone = repeat.get("zone") or ctx.tz
    start = values.get("start_utc")
    if start:
        dtstart = event_local(*span_of(values), zone)[0]
    else:
        # a task with a due repeats from its due's day (8 Nov: "pay rent" due the 1st came due the 1st, the 31st, …
        # as its offset was counted from today)
        # Friday's day of it, not the calendar's (12 Nov: due at midnight, its copies began at 4am the day it was due,
        # four hours after it was due)
        due = planning_date(parse_utc(values["due_utc"]), zone, ctx.day_start) if values.get("due_utc") else ctx.today
        if due > ctx.today:  # "pset due sunday", repeating every Friday: each Friday's is due that Sunday
            due = day_due_on(on_last_days(rule), due)
        dtstart = repeat.get("dtstart_local") or format_local(local_midnight(due) + timedelta(minutes=ctx.day_start))
        rule = skips_at(rule, parse_local(dtstart).time())  # given at its due's time, and its days begin here
    offsets = {k: repeat.get(k) for k in ("release_offset_min", "due_offset_min")}
    for key, field in (("release_offset_min", "release_utc"), ("due_offset_min", "due_utc")):
        if not start and offsets[key] is None and values.get(field):
            # "lunch every day 11:30am-2:30pm": the first day's window, kept for every day after
            offsets[key] = (to_local(parse_utc(values[field]), zone) - parse_local(dtstart)) // timedelta(minutes=1)
    return {"rrule": rule, "dtstart_local": dtstart, "zone": zone, **offsets}


# What an item's repeat doesn't copy: who it is, and where it stands.
NOT_REPEATED = ("id", "status", "series_id", "occurrence_date", "occurrence_n", "detached", "created_utc",
                "updated_utc", "completed_utc")  # fmt: skip


@command("repeat", affects_plan=True)
def repeat(ctx: Ctx, inp: RepeatInput) -> SeriesOut:
    """Make something you have repeat from its own date and time ("Salsa every Friday", for this Friday's Salsa);
    it stays the first time, with what you've done on it. One from a Google calendar Friday may change repeats there
    (30 Oct: "the friday night salsa that's on this week should be a weekly event" failed with "make it repeat
    there"): the calendar gets the repeat, and its later times come in from it as this series' occurrences."""
    item = require_item(ctx, inp.id)
    if item.series_id is not None:
        raise FieldError("id", f"{item.title} repeats already; change how in its drawer")
    link = event_link(ctx.conn, ctx.user_id, item.id or 0)
    made_here = link is not None and friday_made(ctx, item.id or 0)
    if link is not None and not made_here:
        if link.kind not in ("gcal", "mac") or not link.event_id or not writes_to(ctx.conn, ctx.user_id, link):
            raise FieldError("id", f"{item.title} comes from {link.calendar or 'your calendar'}: make it repeat there")
        # the repeat's id in the calendar: Google's event, or EventKit's identifier (an occurrence's start dropped)
        found = re.match(r"^(.*)@\d+$", link.event_id) if link.kind == "mac" else None
        rule = rule_from(ctx, inp.every)
        if item.start_utc:
            # this time is the repeat's first, so its own day must be one of the rule's ("every sat", for a Friday's,
            # would leave it out, and the calendar's times and Friday's wouldn't match)
            local = to_local(parse_utc(item.start_utc), ctx.tz)
            day = DAYS[local.weekday()]
            days = next((p.removeprefix("BYDAY=") for p in rule.split(";") if p.startswith("BYDAY=")), "")
            if days and day not in [d[-2:] for d in days.split(",")]:
                raise FieldError("every", f"{item.title} is on a {local:%A}: repeat it from there, or move it first")
            dates = next((p.removeprefix("BYMONTHDAY=") for p in rule.split(";") if p.startswith("BYMONTHDAY=")), "")
            from_the_end = local.day - monthrange(local.year, local.month)[1] - 1  # -1: the month's last day
            if dates and not {str(local.day), str(from_the_end)} & set(dates.split(",")):
                # 23 Dec, the audit: "month 15" for one on the 20th was taken
                own = ordinal(local.day)
                raise FieldError("every", f"{item.title} is on the {own}: repeat it from there, or move it first")
        return repeat_in_calendar(ctx, item, found[1] if found else link.event_id, rule)
    values = {k: v for k, v in vars(item).items() if v is not None and k not in NOT_REPEATED}
    repeat_of: dict[str, Any] = {"every": inp.every}
    if not item.start_utc and item.due_utc:
        # a task repeats from its own due day (it began from today's, so a Friday's came due on the wrong days)
        # Friday's day of the due, not the calendar's: one due at midnight belongs to the day before it (12 Nov)
        day = planning_date(parse_utc(item.due_utc), ctx.tz, ctx.day_start)
        repeat_of["dtstart_local"] = format_local(local_midnight(day) + timedelta(minutes=ctx.day_start))
    series_id = new_series(ctx, values, repeat_of)
    if item.id in (kv_get(ctx.conn, "friday_only_events", [], ctx.user_id) or []):
        keep_calendar(ctx, series_id, "")  # one you kept only in Friday: its repeats stay here too
    elif made_here and link is not None and link.calendar_id:
        keep_calendar(ctx, series_id, link.calendar_id)  # each later time goes where this one went
    series = as_series(load_series(ctx, series_id))
    times = materialize(series, ctx.today, ctx.settings["time"].materialize_days, ctx.tz, set())
    mine = next((t for t in times if (t.start_utc or t.due_utc) == (item.start_utc or item.due_utc)), None)
    if mine is None and times and not item.start_utc and not item.due_utc:
        # a to-do with no day of its own is the repeat's first, on that one's days (23 Dec, the audit: it stayed as it
        # was, beside a first one of the repeat's own)
        mine = times[0]
        window = {"release_utc": mine.release_utc, "due_utc": mine.due_utc, "firmness": mine.firmness}
        ctx.db.update("items", {"id": item.id}, window)
    if mine is not None:  # this one is the first time; the series makes the rest
        ctx.db.update("items", {"id": item.id}, {"series_id": series_id, "occurrence_date": mine.occurrence_date,
                                                 "occurrence_n": mine.occurrence_n})  # fmt: skip
    else:  # its own day isn't one of the rule's ("every weekday" for a Saturday's): it stays, beside the repeat
        # on Friday's day of it, as its repeats count their days (a due at midnight is the day before's)
        when = planning_date(parse_utc(item.start_utc or item.due_utc or ctx.now_text), ctx.tz, ctx.day_start)
        ctx.db.update("items", {"id": item.id}, {"series_id": series_id, "occurrence_date": f"{when:%Y-%m-%d}",
                                                 "occurrence_n": 0, "detached": 1})  # fmt: skip
    materialize_series(ctx, series_id)
    return series_out(ctx, series_id)


def friday_made(ctx: Ctx, item_id: int) -> bool:
    """An event Friday made and saved to a calendar, rather than one read from it (8 Nov, a user: one made here and
    then made to repeat was handed to Google to repeat, and Friday showed one time until the next read, or for good
    when it doesn't read that calendar): a save of it went to make it there."""
    if (at := places(ctx.conn, ctx.user_id, item_id).get(item_id)) is not None and at.calendar is not None:
        return at.ours  # on another device's calendar, which knows (commands/places.py)
    if event_link(ctx.conn, ctx.user_id, item_id) is None:
        return False
    return one(ctx.conn, f"SELECT 1 FROM event_writes w WHERE w.item_id = ? AND {MAKES_IT}", [item_id]) is not None


def repeat_in_calendar(ctx: Ctx, item: Any, event_id: str, rule: str) -> SeriesOut:
    """The repeat goes to the event's calendar (`event_writes` op `repeat`: sent to Google, or made by the Mac app
    through EventKit for one of the Mac's calendars), and the series that mirrors a calendar's repeat is made now,
    this time its first: the next sync takes the later times in as its occurrences without asking
    (`suggesting.said_of_series`), and keeps this one (the write ties it to the repeat's first time)."""
    batch = f"repeat:{event_id}"
    row = ctx.db.fetch("items", {"id": item.id})
    assert row is not None
    series_id = mirror(ctx, row, batch, f"gcal:{event_id}", rule)
    on = format_local(to_local(parse_utc(item.start_utc), ctx.tz))[:10]
    ctx.db.update("items", {"id": item.id}, {"series_id": series_id, "occurrence_date": on, "occurrence_n": 1})
    queue(ctx.db, item.id, "repeat", ctx.now_text, rule=rule)
    return series_out(ctx, series_id)


def template_of(ctx: Ctx, values: dict[str, Any]) -> dict[str, Any]:
    """The item fields every occurrence gets, preset applied and checked on a sample occurrence."""
    length = values.pop("length_min", None)
    sample = {k: v for k, v in values.items() if k not in TIME_KEYS}
    if length is not None:  # a fixed sample needs some start and end to validate
        sample |= {"start_utc": "2000-01-01T00:00Z", "end_utc": "2000-01-01T01:00Z"}
    else:  # and a flexible one the window every occurrence gets (a target needs one)
        sample |= {"release_utc": "2000-01-01T00:00Z", "due_utc": "2000-01-08T00:00Z"}
    item = new_item(ctx, sample)
    if item.when != "fixed" and item.amount in ("fixed", "elastic") and item.firmness == "none":
        item.firmness = "soft"  # an occurrence belongs to its window; with none it could drift into the next one's
    template = {k: v for k, v in vars(item).items() if v is not None and k not in (*TIME_KEYS, "id", "status")}
    return template | ({"length_min": length} if length is not None else {})


def load_series(ctx: Ctx, series_id: int) -> dict[str, Any]:
    found = one(ctx.conn, "SELECT * FROM series WHERE user_id = ? AND id = ?", [ctx.user_id, series_id])
    if found is None:
        raise FieldError("id", f"no series {series_id}")
    return found


def rule_of(row: dict[str, Any], rule: str | None = None) -> str:
    """A repeat's rule (or another it's to have) as Friday reads it: its own to-dos and routines are on a shorter
    month's last day (24 Dec, the user's answer: one on the 31st was skipped there); events, and whatever a calendar
    keeps, pass that month over as the calendar does. Read so, never saved so: the saved rule stays what you chose."""
    rule = rule or row["rrule"]
    return on_last_days(rule, own_day_of(rule)) if its_own_to_do(row) else rule


def its_own_to_do(row: dict[str, Any]) -> bool:
    """Whether a repeat is a to-do or a routine Friday keeps, not an event or a calendar's."""
    template = json.loads(row["template"])
    return not row["external_id"] and template.get("when", template.get("when_kind")) != "fixed"


def its_day_kept(row: dict[str, Any], rule: str, first: date) -> str:
    """The rule of a repeat's later part, which begins on `first`: one that only says how often ("every month") is on
    the day it begins, so one begun on a shorter month's last day keeps the day it was on (24 Dec, the user's answer:
    it goes back to the 31st the month after, and never stays on the 28th)."""
    rule, was = without_own_day(rule), rule_parts(row["rrule"])
    if not its_own_to_do(row) or names_days(rule) or names_days(row["rrule"]):
        return rule  # its days are said
    if was.get("FREQ") not in ("MONTHLY", "YEARLY") or rule_parts(rule).get("FREQ") != was["FREQ"]:
        return rule
    own = own_day_of(row["rrule"]) or parse_local(row["dtstart_local"]).day
    return f"{rule};{OWN_DAY}{own}" if first.day == monthrange(first.year, first.month)[1] < own else rule


def as_series(row: dict[str, Any]) -> Series:
    return Series(
        row["id"],
        json.loads(row["template"]),
        rule_of(row),
        row["dtstart_local"],
        row["created_utc"],
        row["per_window"],
        row["release_offset_min"],
        row["due_offset_min"],
        bool(row["active"]),
        row["zone"],
    )


def materialize_series(ctx: Ctx, series_id: int) -> int:
    """Create the missing occurrences from today to `materialize_days` ahead; returns how many. Each time of a
    repeating event made here goes to its calendar, as a one-off event does (28 Oct: Gym, CUAI and Salsa, repeats,
    were never put on Google): one event there per time, so each changes or goes on its own."""
    row = load_series(ctx, series_id)
    series = as_series(row)
    existing = {
        (r["occurrence_date"], r["occurrence_n"])
        for r in rows(ctx.conn, "SELECT occurrence_date, occurrence_n FROM items WHERE series_id = ?", [series_id])
    }
    made = materialize(series, ctx.today, ctx.settings["time"].materialize_days, ctx.tz, existing)
    calendar = calendar_of(ctx, series_id)
    for item in made:
        item_id = insert_item(ctx, with_defaults(decided(ctx, item)))
        if not row["external_id"]:  # a calendar's own repeat is that calendar's already
            queue_event_write(ctx, require_item(ctx, item_id), "save", target=calendar)
    return len(made)


def as_made(row: dict[str, Any], item: Item) -> Item:
    """One time of a repeat as its repeat makes it, whatever you changed on it; which it is and its days are its own."""
    template = {k: v for k, v in json.loads(row["template"]).items() if k in ITEM_FIELDS}
    own = {k: getattr(item, k) for k in (*NOT_REPEATED, *TIME_KEYS)}
    return with_defaults(Item(**template | own))


def remove_future_occurrences(
    ctx: Ctx,
    series_id: int,
    from_day: date,
    and_later: bool = False,
    from_calendar: bool = True,
    keep_changed: bool = True,
    keep: Set[int] = frozenset(),
) -> list[int]:
    """Delete undone occurrences from `from_day` on; returns the ones kept: being timed (you're on it now, so it isn't
    taken from under the timer), those named in `keep`, and with `keep_changed`, those changed on their own (detached:
    a split repeat keeps them). Deleting or stopping the repeat takes those too (30 Nov: a calendar read had changed
    every time of Armenian Conversation Hours, and Delete left them all). `and_later`: on a calendar, every later time
    goes from there too, those Friday hasn't made yet included (the repeat itself is going)."""
    kept = []
    timed = {r["item_id"] for r in rows(ctx.conn, "SELECT item_id FROM timer WHERE user_id = ?", [ctx.user_id])}
    there = set(event_links(ctx.conn, ctx.user_id)) | being_made(ctx.conn, ctx.user_id)
    for row in rows(
        ctx.conn,
        "SELECT id, detached FROM items WHERE series_id = ? AND status = 'todo' AND occurrence_date >= ?",
        [series_id, from_day.isoformat()],
    ):
        if (keep_changed and row["detached"]) or row["id"] in timed or row["id"] in keep:
            kept.append(row["id"])
        else:
            remove_occurrence(ctx, row["id"], row["id"] in there, and_later, from_calendar)
    return kept


def remove_occurrence(
    ctx: Ctx, item_id: int, on_calendar: bool, and_later: bool = False, from_calendar: bool = True
) -> None:
    if on_calendar:
        # On a calendar: taken off it too, and kept here as dropped so the calendar's copy stays tied to it until
        # it's gone (deleted outright, the calendar would bring it back as an event of its own). A calendar's own
        # repeat switched off leaves the calendar alone (audit, 8 Nov: it deleted the next 12 weeks from Google).
        dropped = replace(require_item(ctx, item_id), status="dropped")
        ctx.db.update("items", {"id": item_id}, {"status": "dropped", "updated_utc": ctx.now_text})
        if from_calendar:
            queue_event_write(ctx, dropped, "delete_from" if and_later else "delete")
    elif worked_on(ctx, item_id):
        # The hours you put in are yours (23 Dec, the audit: a repeat stopped, or an ongoing project paused, on the
        # day of a time you'd worked on took that work with it): out of the plan, its time kept in your history.
        ctx.db.update("items", {"id": item_id}, {"status": "dropped", "updated_utc": ctx.now_text})
    else:
        delete_item(ctx, item_id)


def worked_on(ctx: Ctx, item_id: int) -> bool:
    """Whether time was put in an item: recorded, or planned earlier and not answered yet (the night counts it)."""
    found = one(
        ctx.conn,
        "SELECT 1 FROM progress WHERE item_id = ? AND minutes > 0 UNION SELECT 1 FROM blocks b "
        "JOIN plans p ON p.id = b.plan_id WHERE p.status = 'current' AND b.item_id = ? AND b.start_utc < ?",
        [item_id, item_id, ctx.now_text],
    )
    return found is not None


def delete_item(ctx: Ctx, item_id: int) -> None:
    """Delete an item and, first, every row that refers to it, so undo can bring all of them back: its steps go on
    without it, what a calendar or mail suggested lets go of it (and is tied to it again by undo), and a timer on it
    stops."""
    for row in rows(ctx.conn, "SELECT id FROM items WHERE parent_id = ?", [item_id]):
        ctx.db.update("items", {"id": row["id"]}, {"parent_id": None})
    for column in ("item_id", "duplicate_of"):
        for row in rows(ctx.conn, f"SELECT id FROM suggestions WHERE {column} = ?", [item_id]):
            ctx.db.update("suggestions", {"id": row["id"]}, {column: None})
    if one(ctx.conn, "SELECT 1 FROM timer WHERE user_id = ? AND item_id = ?", [ctx.user_id, item_id]):
        ctx.db.delete("timer", {"user_id": ctx.user_id, "item_id": item_id})
    for table, column in (
        ("pins", "item_id"),
        ("dependencies", "item_id"),
        ("dependencies", "depends_on_id"),
        ("progress", "item_id"),
    ):
        for row in rows(ctx.conn, f"SELECT id FROM {table} WHERE {column} = ?", [item_id]):
            ctx.db.delete(table, {"id": row["id"]})
    ctx.db.delete("items", {"id": item_id})


def edit_series_from(
    ctx: Ctx,
    series_id: int,
    from_date: str,
    given: dict[str, Any],
    every: str | None = None,
    per_window: int | None = None,
    offsets: dict[str, int] | None = None,
    zone: str | None = None,
) -> int:
    """End the series the day before `from_date` and start a changed copy on it; returns the new series id. One that
    hasn't begun yet, changed from its first time on, changes itself. The times you did, skipped, dropped, are on now
    or changed alone go along as they are, so none of them is made again (23 Dec, the audit). `offsets`: a new window
    (`release_offset_min`, `due_offset_min` from the day's start), as a meal's learned time gives, on `zone`'s clock
    when given (the copy is then on it), else on the repeat's own."""
    old = load_series(ctx, series_id)
    shown = date.fromisoformat(from_date)
    day = own_day(ctx, old, shown)
    at = parse_local(old["dtstart_local"]).time()
    values = to_item_values(ctx, given)
    template_times = {}
    begins_on, apart = day, day - shown  # where a new pattern starts, and how far its days are from those you see
    opened = moved_to(ctx, old, shown) if every else None  # the time you're changing, on another day than its own
    since = stood_from(old, opened, day) if opened else day
    if opened and not values.get("start_utc") and rule_days(rule_from(ctx, str(every)), shown, shown):
        # one week's moved to 6pm, then "every week on this day": the later weeks are at 6pm too, as long as that one is
        # (24 Dec, the user's answer: they kept the time it was moved from)
        values = {"start_utc": opened["start_utc"], "end_utc": opened["end_utc"]} | values
    if values.get("start_utc"):
        # a new pattern with its time (8 Nov: the editor sent the time as an edit first, which split the repeat once,
        # and the pattern split it again: every Wednesday twice): one split, at the new time and length
        clock = clock_of(ctx, old, values["start_utc"], values.get("end_utc"))
        moved = to_local(parse_utc(values["start_utc"]), clock)
        at = moved.time()
        seen = to_local(parse_utc(values["start_utc"]), ctx.tz).date()
        # on the day you set, an earlier one too, but never beside a time the repeat had before (24 Dec, the audit: a
        # Wednesday's moved to Tuesday with a new pattern was gone, and the first was on the Thursday or a week later)
        before = time_before(old, since)
        begins_on = max(moved.date(), before + timedelta(days=1)) if before else moved.date()
        apart = moved.date() - seen
        if values.get("end_utc"):
            begins_utc, ends_utc = parse_utc(values["start_utc"]), parse_utc(values["end_utc"])
            at = parse_local(event_local(begins_utc, ends_utc, clock)[0]).time()
            template_times["length_min"] = lasts(begins_utc, ends_utc, clock)
    if every is None:
        first = continued_from(old, day)
        if values.get("start_utc"):
            first = datetime.combine(first.date(), at)  # the same days, at the time you gave
    else:  # a new rule starts on its first day from then (a start on a day it leaves out would be kept as placed)
        begins = datetime.combine(begins_on, at)
        rule = days_shifted(rule_from(ctx, every), apart)
        first = next_occurrence(rule_of(old, rule), begins, begins - timedelta(seconds=1)) or begins
        if first.date() != begins_on:
            opened = None  # the new pattern doesn't have the day it's on: it stays, a time changed alone
    if opened:  # it's the first of the new pattern: from its own day on, unless another time comes between
        day = since
    begun = day <= ctx.today or one(
        ctx.conn, "SELECT 1 FROM items WHERE series_id = ? AND occurrence_date < ?", [series_id, day.isoformat()]
    )
    whole = not begun and day <= parse_local(old["dtstart_local"]).date()
    dealt = [r for r in dealt_with(ctx, series_id, day) if r["id"] != (opened or {}).get("id")]
    template = json.loads(old["template"])
    if "duration_min" in given and template.get("when") != "fixed":
        values |= whose_length(given) | {"duration_units": values["duration_units"] or template.get("duration_units")}
    template |= with_its_most(template, without_times(values)) | template_times
    rule = its_day_kept(old, rule if every else old["rrule"], first.date())
    changed = {
        "template": json.dumps(template),
        "zone": zone or old["zone"] or ctx.tz,  # the later part of a repeat keeps its zone, unless given another
        "rrule": counted_on(rule, rule_of(old), parse_local(old["dtstart_local"]), day),
        "dtstart_local": format_local(first),
        "per_window": per_window or old["per_window"],
        "release_offset_min": old["release_offset_min"],
        "due_offset_min": old["due_offset_min"],
        **(windowed(ctx, old, template, values, first) if template.get("when") != "fixed" else {}),
        **(offsets or {}),
        "min_gap_days": old["min_gap_days"],  # 24 Dec, the audit: "at least 5 days apart" was forgotten
        "updated_utc": ctx.now_text,
    }
    begun_already = worked_times(ctx, series_id, day, changed)
    remove_future_occurrences(ctx, series_id, day, keep={r["id"] for r in begun_already})
    stay_open = [*begun_already, *([opened | {"occurrence_date": begins_on.isoformat()}] if opened else [])]
    if whole:
        # nothing came before: ended the day before it began, it stayed as an empty row in Settings until that day, and
        # set to go on there it had every time twice (23 Dec, the audit)
        stay = {r["id"] for r in dealt} | set(put_away(old))
        for r in rows(ctx.conn, "SELECT id FROM items WHERE series_id = ? AND status = 'dropped'", [series_id]):
            if r["id"] not in stay:  # taken off its calendar just now: its day is made again as the repeat is now
                ctx.db.update("items", {"id": r["id"]}, {"series_id": None})
        ctx.db.update("series", {"id": series_id}, changed)
        check_changed(ctx, series_id, series_id)
        for r in stay_open:
            goes_along(ctx, r, series_id, values)
        materialize_series(ctx, series_id)
        return series_id
    ending = {"rrule": ending_before(old["rrule"], day), "updated_utc": ctx.now_text}
    ctx.db.update("series", {"id": series_id}, ending)
    # a stopped repeat changed stays stopped (audit, 12 Nov: it started again)
    stopped = {"active": old["active"], "stopped_items": None if old["stopped_items"] is None else "[]"}
    new_id = ctx.db.insert("series", changed | stopped | {"created_utc": ctx.now_text})
    check_changed(ctx, new_id, series_id)
    keep_calendar(ctx, new_id, calendar_of(ctx, series_id))  # the changed copy goes where the series went
    for r in dealt:
        stand_in(ctx, r["id"], new_id, r["occurrence_date"], r["occurrence_n"])
    for r in stay_open:
        goes_along(ctx, r, new_id, values)
    materialize_series(ctx, new_id)
    return new_id


def moved_to(ctx: Ctx, row: dict[str, Any], shown: date) -> dict[str, Any] | None:
    """A repeating event's time that you changed alone, on the day you see it on (24 Dec, the audit: this week's moved
    to Thursday, then "Every week on Thursday", was there twice, as it still stood for its Wednesday). None when
    another of its times is on that day too: which one you mean can't be told."""
    lo, hi = (format_utc(to_utc(local_midnight(d), ctx.tz)) for d in (shown, shown + timedelta(days=1)))
    found = rows(
        ctx.conn,
        "SELECT id, detached, occurrence_date, occurrence_n, start_utc, end_utc FROM items WHERE series_id = ? "
        "AND status = 'todo' AND when_kind = 'fixed' AND start_utc >= ? AND start_utc < ?",
        [row["id"], lo, hi],
    )
    return found[0] if len(found) == 1 and found[0]["detached"] and found[0]["occurrence_date"] else None


def stood_from(row: dict[str, Any], moved: dict[str, Any], day: date) -> date:
    """The day a time moved to `day` changes its repeat from: the one it stood for, unless another of the repeat's times
    comes between the two."""
    own = date.fromisoformat(moved["occurrence_date"])
    start = parse_local(row["dtstart_local"])
    between = occurrences(row["rrule"], start, local_midnight(own + timedelta(days=1)), local_midnight(max(own, day)))
    return day if between else min(own, day)


def time_before(row: dict[str, Any], day: date) -> date | None:
    """The day of a repeat's last time before `day`."""
    start = parse_local(row["dtstart_local"])
    found = occurrences(row["rrule"], start, start, local_midnight(day))
    return found[-1].date() if found else None


def worked_times(ctx: Ctx, series_id: int, day: date, changed: dict[str, Any]) -> list[dict[str, Any]]:
    """A repeat's open to-dos from `day` on that you've put time in and that it still has as `changed`: they go along,
    with that time (24 Dec, the audit: 30 minutes read, then Reading made 45 minutes from today on: all 45 to do)."""
    open_ = rows(
        ctx.conn,
        "SELECT id, occurrence_date, occurrence_n FROM items WHERE series_id = ? AND status = 'todo' AND detached = 0 "
        "AND when_kind != 'fixed' AND occurrence_date >= ?",
        [series_id, day.isoformat()],
    )
    found = [r for r in open_ if worked_on(ctx, r["id"])]
    if not found:
        return []
    first, until = parse_local(changed["dtstart_local"]), max(r["occurrence_date"] for r in found)
    rule = rule_of(load_series(ctx, series_id) | changed)
    days = occurrences(rule, first, first, local_midnight(date.fromisoformat(until) + timedelta(days=1)))
    return [r for r in found if r["occurrence_date"] in {d.date().isoformat() for d in days}]


def goes_along(ctx: Ctx, row: dict[str, Any], series_id: int, values: dict[str, Any]) -> None:
    """An open time as the changed repeat's one of its day, with what was changed: a new time of day too, when one was
    given, and it's one of the repeat's own again."""
    stand_in(ctx, row["id"], series_id, row["occurrence_date"], row["occurrence_n"] or 1)
    before = require_item(ctx, row["id"])
    timed = before.when != "fixed" or bool(values.get("start_utc"))
    timing = timing_on(ctx, load_series(ctx, series_id), row["occurrence_date"]) if timed else {}
    its = with_its_most(vars(before), without_times(values)) | timing
    after = replace(before, **its, detached=before.detached and not timed)
    if amount_units(after) != amount_units(before):
        after.min_chunk_units = fitted_chunk(ctx, before, after)
    validate(after)
    update_item(ctx, before, after)
    queue_event_write(ctx, after, "save", target=calendar_of(ctx, series_id))


def windowed(
    ctx: Ctx, row: dict[str, Any], template: dict[str, Any], values: dict[str, Any], first: datetime
) -> dict[str, int | None]:
    """A to-do repeat's new opening and due, counted from each time's beginning, from the ones given for its `first`;
    one taken off (null) leaves it its own window's (24 Dec, the audit: the due stayed, and Friday said it was done)."""
    offsets = {k: row[k] for k in OFFSETS.values()}
    for field, offset in OFFSETS.items():
        if field not in values:
            continue
        offsets[offset] = None
        if values[field]:
            offsets[offset] = (to_local(parse_utc(values[field]), clock_of(ctx, row)) - first) // timedelta(minutes=1)
    if "due_utc" in values and not values["due_utc"] and offsets["release_offset_min"] is not None:
        offsets["due_offset_min"] = own_end(ctx, row | {"template": json.dumps(template)}, first)
    return offsets


OFFSETS = {"release_utc": "release_offset_min", "due_utc": "due_offset_min"}


def own_end(ctx: Ctx, row: dict[str, Any], opens: datetime) -> int | None:
    """Where a to-do repeat's own window ends, in minutes from the time it opens: the due one needs that has an opening
    of its own and no due (with none, its later times had no due at all: 23 Dec, the audit)."""
    ends = occurrence_timing(as_series(row | dict.fromkeys(OFFSETS.values())), opens, ctx.tz).get("due_utc")
    return (to_local(parse_utc(ends), clock_of(ctx, row)) - opens) // timedelta(minutes=1) if ends else None


def own_day(ctx: Ctx, row: dict[str, Any], shown: date) -> date:
    """The day a repeat itself has for its time you see on `shown`: a New York 8pm on a Tuesday is Wednesday 1am or
    2am in Vienna (23 Dec, the audit)."""
    first, template = parse_local(row["dtstart_local"]), json.loads(row["template"])
    all_day = first.time() == time.min and (template.get("length_min") or 0) % 1440 == 0
    if template.get("when") != "fixed" or all_day or (row["zone"] or ctx.tz) == ctx.tz:
        return shown
    near = [shown + timedelta(days=n) for n in (-1, 0, 1)]
    seen = {to_local(to_utc(datetime.combine(d, first.time()), row["zone"]), ctx.tz).date(): d for d in near}
    return seen.get(shown, shown)


def first_shown(ctx: Ctx, row: dict[str, Any]) -> date:
    """The day you see a repeat's first time on (`own_day` the other way round)."""
    first = parse_local(row["dtstart_local"]).date()
    near = [first + timedelta(days=n) for n in (0, -1, 1)]
    return next((d for d in near if own_day(ctx, row, d) == first), first)


def dealt_with(ctx: Ctx, series_id: int, day: date) -> list[dict[str, Any]]:
    """The times of a repeat from `day` on that are settled: done, skipped or dropped by you, changed alone, or being
    timed now. Not those an end or a stop put away, which come back when it goes on."""
    timed = {r["item_id"] for r in rows(ctx.conn, "SELECT item_id FROM timer WHERE user_id = ?", [ctx.user_id])}
    away = put_away(load_series(ctx, series_id))
    held = "SELECT id, status, detached, occurrence_date, occurrence_n FROM items WHERE series_id = ? "
    found = rows(ctx.conn, held + "AND occurrence_date >= ? ORDER BY occurrence_date, id", [series_id, day.isoformat()])
    return [r for r in found if r["id"] not in away and (r["status"] != "todo" or r["detached"] or r["id"] in timed)]


def put_away(row: dict[str, Any]) -> set[int]:
    """The times ending or stopping a repeat took off a calendar."""
    return {i for key in ("ended_items", "stopped_items") for i in json.loads(row[key] or "[]")}


def stand_in(ctx: Ctx, item_id: int, series_id: int, day: str, n: int) -> None:
    """A settled time as the repeat's one of `day`, whatever day it's on itself; beside one already there."""
    taken = {r["occurrence_n"] for r in rows(ctx.conn, "SELECT occurrence_n FROM items WHERE series_id = ? AND "
                                             "occurrence_date = ? AND id != ?", [series_id, day, item_id])}  # fmt: skip
    n = n if n not in taken else max(taken) + 1
    ctx.db.update("items", {"id": item_id}, {"series_id": series_id, "occurrence_date": day, "occurrence_n": n})


def check_changed(ctx: Ctx, series_id: int, was: int) -> None:
    """A changed repeat is one `add` would make: its first time is checked as an item's (23 Dec: a change was written
    unchecked, so it broke in the database, or left times that no page could change)."""
    series = as_series(load_series(ctx, series_id))
    if series.template.get("when") == "fixed" and series.template.get("length_min") is None:
        raise FieldError("start", "say when it starts and ends")
    first = parse_local(series.dtstart_local)
    sample = with_defaults(make_occurrence(series, first, 0, occurrence_timing(series, first, ctx.tz)))
    validate(sample)
    parent = load_item(ctx.conn, sample.parent_id, ctx.user_id) if sample.parent_id is not None else None
    if parent is not None and parent.series_id in (was, series_id):
        raise FieldError("parent_id", f"{sample.title} can't be inside itself or what's inside it")
    check_parent(ctx, None, sample.parent_id)


def continued_from(old: dict[str, Any], day: date) -> datetime:
    """Where the same repeat picks up from `day`: its next time on or after it, not the day itself (7 Nov: a yearly
    birthday edited from today started again today, every one of them, as its rule takes its date from the start)."""
    start = parse_local(old["dtstart_local"])
    found = next_occurrence(rule_of(old), start, datetime.combine(day, time.min) - timedelta(microseconds=1))
    return found or datetime.combine(day, start.time())


def clock_of(ctx: Ctx, row: dict[str, Any], start_utc: str | None = None, end_utc: str | None = None) -> str:
    """The zone a repeat's numbers (its start, window and due) are on: the one it was made in (C87: a 2pm New York
    lecture is 2pm New York time after a move); a whole-day time, yours wherever you are, as its times are made
    (C70). A time you give it is written on this clock (20 Dec: after a move to Vienna, a time read on Vienna's clock
    went into a New York repeat as it was, six hours off)."""
    if start_utc and end_utc and all_day_dates(parse_utc(start_utc), parse_utc(end_utc), ctx.tz) is not None:
        return ctx.tz
    return row.get("zone") or ctx.tz


def without_times(values: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in values.items() if k not in TIME_KEYS}


def retimed(ctx: Ctx, row: dict[str, Any], item: Any, times: dict[str, str | None]) -> dict[str, Any]:
    """The series' row once one of its times has new times from then on (31 Oct: "Salsa at 1:25 from the 7th on"
    moved nothing): a fixed one's time of day and length; a window's opening and due, from its day's start. Within
    the day: a repeat moves to another day by changing how it repeats."""
    template = json.loads(row["template"])
    first = parse_local(row["dtstart_local"])
    if re.search(r"FREQ=(HOURLY|MINUTELY|SECONDLY)|BY(HOUR|MINUTE|SECOND)=", row["rrule"].upper()):
        raise FieldError("start", f"{item.title}'s times are part of how it repeats: change them one at a time")
    if template.get("when") == "fixed":
        new_start, new_end = times.get("start_utc", item.start_utc), times.get("end_utc", item.end_utc)
        zone = clock_of(ctx, row, new_start, new_end)
        was = to_local(parse_utc(item.start_utc), clock_of(ctx, row, item.start_utc, item.end_utc))
        start, end = to_local(parse_utc(new_start), zone), to_local(parse_utc(new_end), zone)
        if start.date() != was.date():
            raise FieldError("start", f"{item.title} moves to another day by changing how it repeats")
        length = (end - start) // timedelta(minutes=1)
        if length <= 0:
            raise FieldError("end", "the end comes before the start")
        return row | {
            "dtstart_local": format_local(datetime.combine(first.date(), start.time())),
            "template": json.dumps(template | {"length_min": length}),
        }
    opens = local_midnight(date.fromisoformat(item.occurrence_date)) + (first - local_midnight(first.date()))
    out = dict(row)
    for key, offset in OFFSETS.items():
        if key in times:  # one taken off is its own window's again (24 Dec, the audit: an error inside Friday)
            local = to_local(parse_utc(times[key]), clock_of(ctx, row)) if times[key] else None
            out[offset] = (local - opens) // timedelta(minutes=1) if local else None
    if "due_utc" in times and not times["due_utc"] and out["release_offset_min"] is not None:
        out["due_offset_min"] = own_end(ctx, row, opens)
    if row["release_offset_min"] is None and row["due_offset_min"] is None and "due_utc" not in times and item.due_utc:
        # its due was the next time's start until now; with an opening of its own it had none (23 Dec, the audit), so
        # it keeps the one this time has
        out["due_offset_min"] = (to_local(parse_utc(item.due_utc), clock_of(ctx, row)) - opens) // timedelta(minutes=1)
    return out


def timing_on(ctx: Ctx, row: dict[str, Any], day: str) -> dict[str, str]:
    """The times the series gives its occurrence on a day."""
    first = parse_local(row["dtstart_local"])
    opens = local_midnight(date.fromisoformat(day)) + (first - local_midnight(first.date()))
    return occurrence_timing(as_series(row), opens, ctx.tz)


def series_out(ctx: Ctx, series_id: int) -> SeriesOut:
    row = load_series(ctx, series_id)
    count = one(ctx.conn, "SELECT count(*) AS n FROM items WHERE series_id = ? AND status = 'todo'", [series_id])
    return SeriesOut(
        id=series_id,
        rule=without_own_day(row["rrule"]),
        description=pattern(ctx, row),
        occurrences=int(count["n"]) if count else 0,
    )


def pattern(ctx: Ctx, row: dict[str, Any]) -> str:
    """How a repeat goes in words, to the end it has: a calendar's own, to the end you gave it here when that's
    earlier (23 Dec, the audit: ended on 5 Nov, it was said to go on until December)."""
    last = ends_of(ctx, row) if row["external_id"] else None
    return describe(with_end(rule_of(row), last) if last else rule_of(row))


def goes(ctx: Ctx, row: dict[str, Any]) -> str:
    """`pattern`, with how many times each it's for: "Every week, 3 times"."""
    return pattern(ctx, row) + (f", {row['per_window']} times" if row["per_window"] > 1 else "")


def added_repeat(ctx: Ctx, series_id: int) -> tuple[str, str]:
    """A repeat just made: its name, and how it goes, as Settings → Repeating says it."""
    row = load_series(ctx, series_id)
    return json.loads(row["template"]).get("title", ""), goes(ctx, row)


def its_rule(ctx: Ctx, row: dict[str, Any]) -> str:
    """A repeat's rule on its own clock; a calendar's is kept as the calendar writes it, its end in UTC."""
    return local_rule(without_own_day(row["rrule"]), row["zone"] or ctx.tz)


@command("series_add", affects_plan=True)
def series_add(ctx: Ctx, inp: SeriesAddInput) -> SeriesOut:
    """Start a repeating item."""
    repeat: dict[str, Any] = {
        "every": inp.every,
        "per_window": inp.per_window,
        "release_offset_min": inp.release_offset_min,
        "due_offset_min": inp.due_offset_min,
    }
    if inp.start_date:
        repeat["dtstart_local"] = format_local(
            local_midnight(date.fromisoformat(inp.start_date)) + timedelta(minutes=ctx.day_start)
        )
    series_id, _ = create_series(ctx, with_alert(all_day_is_free(given_fields(inp))), repeat)
    return series_out(ctx, series_id)


@command("series_edit", affects_plan=True)
def series_edit(ctx: Ctx, inp: SeriesEditInput) -> SeriesOut:
    """Change a series from a date on (left out: from today, or from its first day when it hasn't begun); an imported
    calendar repeat's tag and kind only."""
    given = given_fields(inp)
    only_tag = set(given) <= OWN_KEYS and inp.every is None and inp.per_window is None
    # A tag, kind, notes or importance isn't about when, so it changes the repeat as it is and its open times, as an
    # imported one's does (3 Nov: from its row in Settings → Repeating, a new tag split "Run" into two rows, one ended
    # and one from today). With a `from_date`, it changes from then on, as before.
    if only_tag and (is_external(ctx, inp.id) or inp.from_date is None):
        return retag_imported(ctx, inp.id, given)
    refuse_external(ctx, inp.id)
    # 24 Dec, the audit: a class from 24 Nov on, asked in October to be on Tuesdays and Thursdays, began the next day
    from_date = inp.from_date or max(ctx.today, first_shown(ctx, load_series(ctx, inp.id))).isoformat()
    new_id = edit_series_from(ctx, inp.id, from_date, given_fields(inp), inp.every, inp.per_window)
    return series_out(ctx, new_id)


@command("series_spacing", affects_plan=True)
def series_spacing(ctx: Ctx, inp: SeriesSpacingInput) -> SeriesOut:
    """Keep a repeat's times at least so many days apart, from when you did the last one (C50); none to stop."""
    load_series(ctx, inp.id)
    refuse_external(ctx, inp.id)
    if inp.days is not None and not 0 < inp.days <= 366:
        raise FieldError("days", "days apart is more than 0 and at most a year")
    ctx.db.update("series", {"id": inp.id}, {"min_gap_days": inp.days, "updated_utc": ctx.now_text})
    return series_out(ctx, inp.id)


@command("series_stop", affects_plan=True)
def series_stop(ctx: Ctx, inp: SeriesRef) -> SeriesOut:
    """Stop a series; its undone future occurrences go (an imported calendar repeat stops coming in too)."""
    from friday.commands.ongoing import no_day_to_resume  # ongoing projects are made of repeats, so it imports this

    found = load_series(ctx, inp.id)
    no_day_to_resume(ctx, inp.id)
    from_day = week_under_way(ctx, found)
    undone = todo_ids(ctx, inp.id, from_day)
    ctx.db.update("series", {"id": inp.id}, {"active": 0, "updated_utc": ctx.now_text})
    # in Friday only for a calendar's own repeat: it stays on the calendar, as switching it off says
    remove_future_occurrences(ctx, inp.id, from_day, from_calendar=not found["external_id"], keep_changed=False)
    # The times taken off a calendar, or worked on, stay here as dropped. Kept, so Start brings back these and not the
    # times you dropped yourself (audit, 12 Nov: those came back too); stopped again, it adds to them. One stopped
    # before Friday kept them (NULL) stays as it was.
    if found["active"] or found["stopped_items"] is not None:
        taken = [i for i in undone if (ctx.db.fetch("items", {"id": i}) or {}).get("status") == "dropped"]
        earlier = [] if found["active"] else json.loads(found["stopped_items"])
        ctx.db.update("series", {"id": inp.id}, {"stopped_items": json.dumps(sorted({*earlier, *taken}))})
    return series_out(ctx, inp.id)


def week_under_way(ctx: Ctx, found: dict[str, Any]) -> date:
    """The day a stopped repeat's undone times go from: today, or for hours a week (an ongoing project) the day its
    week under way began, as they're planned all through it (23 Dec, the audit: paused on a Wednesday, the rest of the
    week was planned all the same). A timer on that week stops, its time kept."""
    if json.loads(found["template"]).get("amount") != "target":
        return ctx.today
    open_ = rows(
        ctx.conn,
        "SELECT id, occurrence_date FROM items WHERE series_id = ? AND status = 'todo' AND due_utc > ? "
        "ORDER BY occurrence_date",
        [found["id"], ctx.now_text],
    )
    for r in open_:
        if one(ctx.conn, "SELECT 1 FROM timer WHERE user_id = ? AND item_id = ?", [ctx.user_id, r["id"]]):
            stop_timer(ctx, item_id=r["id"])
    return min(ctx.today, date.fromisoformat(open_[0]["occurrence_date"])) if open_ else ctx.today


@command("series_end", affects_plan=True)
def series_end(ctx: Ctx, inp: SeriesEndInput) -> SeriesOut:
    """When a repeat stops (4 Dec, the user: "add functionality for making a repeat have a stop date"; for repeating
    events: the editor's Ends, "Make this the last one" on its card, Settings → Repeating). Its times after the last
    day go, from your calendars too for Friday's own; what you did stays. A calendar's own repeat keeps its rule there
    and Friday's stop date beside it: no time after it comes in. A later date, or none, brings back the times an
    earlier one took, and makes the rest."""
    found = load_series(ctx, inp.id)
    start = parse_local(found["dtstart_local"])
    external = bool(found["external_id"])
    if inp.last_id is not None:
        item = require_item(ctx, inp.last_id)
        if item.series_id != inp.id or not item.occurrence_date:
            raise FieldError("last_id", f"T{inp.last_id} isn't one of this repeat's times")
        last: date | None = date.fromisoformat(item.occurrence_date)
    elif inp.times is not None:
        last = last_day(rule_of(found, with_end(found["rrule"], times=inp.times)), start)
    else:
        last = date.fromisoformat(inp.last) if inp.last else None
    if last is not None and last < start.date():
        raise FieldError("last", f"{template_title(found)} starts {month_day(start)}: end it on that day or later")
    if last is not None and last < ctx.today and inp.last_id is None and coming(ctx, found) != 0:
        # 24 Dec, the audit: "Before your next break" offered one already over, and every time to come went
        raise FieldError(
            "times" if inp.times is not None and not inp.last else "last",
            f"{template_title(found)} has times still to come, and {month_day(last)} is over. End it today "
            f"({month_day(ctx.today)}) or later, or open the time it ended with and choose “Make this the last one”",
        )
    if external:
        ctx.db.update("series", {"id": inp.id}, {"ends_on": last.isoformat() if last else None})
        end_in_calendar(ctx, inp.id, last)
    else:
        times = inp.times if inp.last_id is None and inp.last is None else None
        rule = with_end(found["rrule"], None if times else last, times)
        ctx.db.update("series", {"id": inp.id}, {"rrule": rule, "updated_utc": ctx.now_text})
    taken = set(json.loads(found["ended_items"] or "[]"))
    if last is not None:
        after = last + timedelta(days=1)
        undone = [r["id"] for r in rows(ctx.conn, "SELECT id FROM items WHERE series_id = ? AND status = 'todo' "
                                        "AND occurrence_date >= ?", [inp.id, after.isoformat()])]  # fmt: skip
        remove_future_occurrences(ctx, inp.id, after, from_calendar=not external, keep_changed=False)
        taken |= {i for i in undone if (ctx.db.fetch("items", {"id": i}) or {}).get("status") == "dropped"}
    dates = {r["id"]: r["occurrence_date"] for r in rows(ctx.conn, "SELECT id, occurrence_date FROM items WHERE "
                                                          "series_id = ?", [inp.id])}  # fmt: skip
    back = sorted(i for i in taken if i in dates and (last is None or dates[i] <= last.isoformat()))
    ended: dict[str, Any] = {"ended_items": json.dumps(sorted(taken - set(back)))}
    if found["active"]:
        if back:
            bring_back_stopped(ctx, inp.id, back)
    elif found["stopped_items"] is not None:
        # switched off, they wait for it to start again (24 Dec, the audit: they came back at once)
        ended["stopped_items"] = json.dumps(sorted({*json.loads(found["stopped_items"]), *back}))
    ctx.db.update("series", {"id": inp.id}, ended)
    if external:
        if last is None or back or (found["ends_on"] and last.isoformat() > found["ends_on"]):
            reread_repeat(ctx, found["external_id"])
    elif found["active"]:
        materialize_series(ctx, inp.id)
    return series_out(ctx, inp.id)


def end_in_calendar(ctx: Ctx, series_id: int, last: date | None) -> bool:
    """A calendar's own repeat ended on its calendar too, where Friday saves changes to it (4 Dec, the user: "update
    the stop date for calendar into google and mac calendars"): a write on one of its times that sets the repeat's end
    (UNTIL that day; none, for never), sent to Google or made by the Mac app. Always a day, never a count: the
    calendar's repeat may have begun before the first time Friday saw. Says whether it was queued."""
    links = event_links(ctx.conn, ctx.user_id)
    found = rows(
        ctx.conn,
        "SELECT id FROM items WHERE series_id = ? ORDER BY status = 'todo' DESC, occurrence_date >= ? DESC, "
        "occurrence_date",
        [series_id, ctx.today.isoformat()],
    )
    time = next((r["id"] for r in found if r["id"] in links), None)
    if time is None or not writes_to(ctx.conn, ctx.user_id, links[time]):
        return False  # kept in Friday only: the calendar still repeats it
    for r in rows(ctx.conn, "SELECT w.id FROM event_writes w JOIN items i ON i.id = w.item_id WHERE i.series_id = ? "
                  "AND w.op = 'end_repeat' AND w.done_utc IS NULL AND w.taken_utc IS NULL", [series_id]):  # fmt: skip
        ctx.db.delete("event_writes", {"id": r["id"]})  # an earlier end not sent yet: this one replaces it
    rule = f"UNTIL={last:%Y%m%d}" if last else ""
    queue(ctx.db, time, "end_repeat", ctx.now_text, rule=rule)
    return True


def delete_on_calendar(ctx: Ctx, series_id: int, from_day: date) -> bool:
    """A calendar's own repeat deleted on its calendar from `from_day` on (6 Dec, the user: classes deleted here on
    2 Dec were still on their Google calendar; their choice "Ask each time"): one "this and every later time" delete,
    sent from its first time on or after that day that's tied to the calendar and gone here (one you're on now stays
    in both). Says whether it was queued: not where the calendar takes no changes from Friday."""
    links = event_links(ctx.conn, ctx.user_id)
    later = (
        "SELECT id FROM items WHERE series_id = ? AND occurrence_date >= ? AND status != 'todo' "
        "ORDER BY occurrence_date, id"
    )
    for r in rows(ctx.conn, later, [series_id, from_day.isoformat()]):
        if r["id"] in links:
            return queue_event_write(ctx, require_item(ctx, r["id"]), "delete_from")
    return False


COUNTED_YEARS = 50  # an end further off is a calendar's way to write "never" (31 Dec 9999): not counted to


def coming(ctx: Ctx, row: dict[str, Any]) -> int | None:
    """A repeat's times still to come ("3 more times", beside its stop date): the ones made, an event's until it's over
    and a to-do's from today on, and the ones its rule has after those, up to its end (24 Dec, the audit: 17 were said
    of 32, as Friday makes them four months ahead). None when its end is too far off to count to."""
    found = one(
        ctx.conn,
        "SELECT sum(status = 'todo' AND CASE when_kind WHEN 'fixed' THEN end_utc > ? ELSE occurrence_date >= ? END) "
        "AS n, max(occurrence_date) AS made_to FROM items WHERE series_id = ?",
        [ctx.now_text, ctx.today.isoformat(), row["id"]],
    )
    made, made_to = (int(found["n"] or 0), found["made_to"]) if found else (0, None)
    ends = ends_of(ctx, row)
    if not row["active"]:
        return made  # switched off, no more are made
    if ends is None or ends.year > ctx.today.year + COUNTED_YEARS:
        return None
    rule = with_end(its_rule(ctx, row), ends) if row["external_id"] else rule_of(row)
    since = max(ctx.today, date.fromisoformat(made_to) + timedelta(days=1)) if made_to else ctx.today
    until = local_midnight(ends + timedelta(days=1))
    later = occurrences(rule, parse_local(row["dtstart_local"]), local_midnight(since), until)
    return made + len(later) * row["per_window"]


def template_title(row: dict[str, Any]) -> str:
    return json.loads(row["template"]).get("title", "It")


def ends_of(ctx: Ctx, row: dict[str, Any]) -> date | None:
    """The day a repeat's last time is on: its rule's end; for a calendar's own, the earlier of the day its calendar
    ends it and the one you gave it here (23 Dec, the audit: one its calendar ended said Never, and stayed in the list
    for good). A calendar's count isn't one: its repeat may have begun before Friday first saw it."""
    if row["external_id"]:
        known = [date.fromisoformat(row["ends_on"])] if row["ends_on"] else []
        if "UNTIL" in rule_parts(row["rrule"]):
            known.append(last_day(its_rule(ctx, row), parse_local(row["dtstart_local"])) or date.max)
        return min(known, default=None)
    return last_day(rule_of(row), parse_local(row["dtstart_local"]))


def todo_ids(ctx: Ctx, series_id: int, from_day: date | None = None) -> list[int]:
    """A repeat's times still to do from today on, or from `from_day`."""
    found = rows(ctx.conn, "SELECT id FROM items WHERE series_id = ? AND status = 'todo' AND occurrence_date >= ?",
                 [series_id, (from_day or ctx.today).isoformat()])  # fmt: skip
    return [r["id"] for r in found]


@command("series_delete", affects_plan=True)
def series_delete(ctx: Ctx, inp: SeriesDeleteInput) -> Changed:
    """Delete a repeat: every undone occurrence goes and what you did stays as history; on a calendar, it goes from
    its first undone time on, every later year or week included. An imported calendar repeat is switched off
    instead, so your calendar doesn't offer it again; with `from_calendar`, it's deleted there too from that time on
    (today, for the whole repeat). From a time of it (`from_id`), that time and every one after
    it go and the repeat ends the day before; the times before it stay (1 Dec, the user: "when i click delete every
    one i mean delete every one starting from that point on")."""
    from friday.commands.ongoing import forget  # ongoing projects are made of repeats, so it imports this

    found = load_series(ctx, inp.id)
    title = json.loads(found["template"]).get("title", "It")
    if inp.from_id is not None:
        clicked = require_item(ctx, inp.from_id)
        if clicked.series_id != inp.id or clicked.occurrence_date is None:
            raise FieldError("from_id", f"{clicked.title} isn't a time of {title}")
        from_day = date.fromisoformat(clicked.occurrence_date)
        earlier = one(ctx.conn, "SELECT 1 FROM items WHERE series_id = ? AND occurrence_date < ? LIMIT 1",
                      [inp.id, from_day.isoformat()])  # fmt: skip
        if earlier is not None or from_day > parse_local(found["dtstart_local"]).date():
            return delete_from(ctx, found, title, from_day, inp.from_calendar)
    if found["external_id"]:
        series_stop(ctx, inp)
        if inp.from_calendar and delete_on_calendar(ctx, inp.id, ctx.today):
            return Changed(message=f"{title} deleted, from today on on your calendar too")
        return Changed(message=f"{title} switched off; your calendar won't bring it back")
    forget(ctx, {inp.id})
    remove_future_occurrences(ctx, inp.id, date.min, and_later=True, keep_changed=False)
    for r in rows(ctx.conn, "SELECT id FROM items WHERE series_id = ?", [inp.id]):
        ctx.db.update("items", {"id": r["id"]}, {"series_id": None, "updated_utc": ctx.now_text})
    ctx.db.delete("series", {"id": inp.id})
    forget_calendar(ctx, inp.id)
    return Changed(message=f"{title} deleted; what you did stays in your history")


def delete_from(ctx: Ctx, found: dict, title: str, from_day: date, from_calendar: bool = False) -> Changed:
    """A repeat's times from `from_day` on deleted and the repeat ended the day before, so they don't come back; on a
    calendar, from that time on. A calendar's own repeat stops coming in from that day, and stays on the calendar
    unless you said to delete it there too (`from_calendar`)."""
    from friday.commands.ongoing import forget, has_weeks_left  # made of repeats, so it imports this

    said_day = day_words(from_day)
    if found["external_id"]:
        remove_future_occurrences(ctx, found["id"], from_day, from_calendar=False, keep_changed=False)
        ctx.db.update("series", {"id": found["id"]}, {"active": 0, "updated_utc": ctx.now_text})
        if from_calendar and delete_on_calendar(ctx, found["id"], from_day):
            said = f"{title} deleted from {said_day} on, on your calendar too; the times before it stay"
            return Changed(message=said)
        return Changed(message=f"{title} switched off from {said_day}; the times before it stay")
    remove_future_occurrences(ctx, found["id"], from_day, and_later=True, keep_changed=False)
    ctx.db.update(
        "series", {"id": found["id"]}, {"rrule": ending_before(found["rrule"], from_day), "updated_utc": ctx.now_text}
    )
    if not has_weeks_left(ctx, found["id"]):
        forget(ctx, {found["id"]})  # nothing of it still to come: no ongoing project any more (24 Dec, the audit)
    return Changed(message=f"{title} deleted from {said_day} on; the times before it stay")


@command("skip", affects_plan=True)
def skip(ctx: Ctx, inp: ItemRef) -> ItemResult:
    """Skip one occurrence of a repeating item."""
    item = require_item(ctx, inp.id)
    if item.series_id is None:
        raise FieldError("id", f"T{inp.id} doesn't repeat; drop it instead")
    if item.status == "done":  # skipped, it was no longer done, though its time was kept (audit, 12 Nov)
        raise FieldError("id", f"{item.title} is done that day: open it again first if you didn't do it")
    if ctx.conn.execute("SELECT 1 FROM timer WHERE user_id = ? AND item_id = ?", [ctx.user_id, inp.id]).fetchone():
        stop_timer(ctx, item_id=inp.id)  # as drop does: its time kept, the timer not left counting (audit, 12 Nov)
    ctx.db.update("items", {"id": inp.id}, {"status": "skipped", "updated_utc": ctx.now_text})
    queue_event_write(ctx, item, "delete")  # one time of a calendar's repeating event: gone from the calendar too
    return ItemResult(item=item_out(ctx, require_item(ctx, inp.id)))


def follow_you(ctx: Ctx, series_ids: list[int], old_zone: str, zone: str) -> None:
    """Repeats that keep their times on your clock wherever you are, as meals do (20 Dec, the user's choice "Meals
    follow me"; every other repeat keeps its real moment, C87): each is on `zone`'s clock from now, and its open times
    from today on are re-timed, except one you changed for its day, which stays the moment you chose."""
    for series_id in series_ids:
        row = load_series(ctx, series_id)
        was_row = row | {"zone": row["zone"] or old_zone}
        if was_row["zone"] == zone:
            continue
        new_row = row | {"zone": zone, "updated_utc": ctx.now_text}
        ctx.db.update("series", {"id": series_id}, {"zone": zone, "updated_utc": ctx.now_text})
        for item in rows(
            ctx.conn,
            "SELECT id, occurrence_date, start_utc, end_utc, release_utc, due_utc FROM items WHERE series_id = ? "
            "AND status = 'todo' AND detached = 0 AND occurrence_date >= ?",
            [series_id, ctx.today.isoformat()],
        ):
            day = item["occurrence_date"]
            was, now = timing_on(ctx, was_row, day), timing_on(ctx, new_row, day)
            if any(item[k] != v for k, v in was.items() if k in item):
                continue  # a time you changed for its day
            times = {k: v for k, v in now.items() if k in item and item[k] != v}
            if times:
                ctx.db.update("items", {"id": item["id"]}, times | {"updated_utc": ctx.now_text})


DAY_START_MOVED = "repeats_day_start_from"  # a day start the repeats still sit at (migration 046), moved once


def follow_day_start_repeats(ctx: Ctx, old: str, new: str) -> int:
    """A new day start moves the repeats' times that sat at the old one; every other time stays at its moment (a
    tester, 4 Dec: weekly to-dos made while the day started at 4am still ended "Sun 4am" once theirs started later,
    not "end of day"; the user's choice "Move them"). A window opening at the old day start opens at the new one, a
    due or opening at it moves to it. Open copies from today on are re-timed, except a time you changed on one; past
    ones keep theirs. Events (a time of their own) and a calendar's repeats aren't touched. Returns how many moved."""
    delta = minutes_of(new) - minutes_of(old)
    if not delta:
        return 0
    moved = 0
    for row in rows(ctx.conn, "SELECT * FROM series WHERE user_id = ? AND external_id IS NULL", [ctx.user_id]):
        if json.loads(row["template"]).get("when") == "fixed":
            continue
        start = parse_local(row["dtstart_local"])
        at_old = lambda moment: moment.hour * 60 + moment.minute == minutes_of(old)  # noqa: E731
        new_start = start + timedelta(minutes=delta) if at_old(start) else start
        changed = {"dtstart_local": format_local(new_start)}
        for key in ("release_offset_min", "due_offset_min"):
            if row[key] is not None:
                moment = start + timedelta(minutes=row[key])
                moment += timedelta(minutes=delta) if at_old(moment) else timedelta(0)
                changed[key] = (moment - new_start) // timedelta(minutes=1)
        if all(changed[k] == row[k] for k in changed):
            continue
        new_row = row | changed | {"updated_utc": ctx.now_text}
        ctx.db.update("series", {"id": row["id"]}, {k: new_row[k] for k in [*changed, "updated_utc"]})
        for item in rows(
            ctx.conn,
            "SELECT id, occurrence_date, release_utc, due_utc FROM items WHERE series_id = ? AND status = 'todo' "
            "AND detached = 0 AND occurrence_date >= ?",
            [row["id"], ctx.today.isoformat()],
        ):
            was, now = timing_on(ctx, row, item["occurrence_date"]), timing_on(ctx, new_row, item["occurrence_date"])
            times = {
                k: now.get(k) for k in ("release_utc", "due_utc") if item[k] == was.get(k) and item[k] != now.get(k)
            }
            if times:
                ctx.db.update("items", {"id": item["id"]}, times | {"updated_utc": ctx.now_text})
        moved += 1
    return moved


@command("materialize", affects_plan=True)
def materialize_all(ctx: Ctx, inp: Empty) -> Changed:
    """Create every active series' missing occurrences (the nightly job runs this), first starting again the ongoing
    projects whose pause has run out, and moving repeats left at a day start you changed before they followed it."""
    from friday.commands.ongoing import resume_paused  # ongoing projects are made of repeats, so it imports this

    if (old := kv_get(ctx.conn, DAY_START_MOVED, None, ctx.user_id)) is not None:
        follow_day_start_repeats(ctx, old, ctx.settings["time"].day_start)
        ctx.db.delete("kv", {"user_id": ctx.user_id, "key": DAY_START_MOVED})
    resume_paused(ctx)
    made = sum(
        materialize_series(ctx, r["id"])
        for r in rows(
            ctx.conn, "SELECT id FROM series WHERE user_id = ? AND active = 1 AND external_id IS NULL", [ctx.user_id]
        )
    )
    return Changed(message=f"{made} new occurrences")


@command("series_resume", affects_plan=True)
def series_resume(ctx: Ctx, inp: SeriesRef) -> SeriesOut:
    """Start a stopped series again; its occurrences come back from today (an imported calendar repeat's with the
    next sync, which reads them again)."""
    from friday.commands.ongoing import no_day_to_resume  # ongoing projects are made of repeats, so it imports this

    found = load_series(ctx, inp.id)
    no_day_to_resume(ctx, inp.id)
    if found["active"]:  # running already: the times you dropped stay dropped (audit, 12 Nov: they came back)
        return series_out(ctx, inp.id)
    ctx.db.update("series", {"id": inp.id}, {"active": 1, "stopped_items": "[]", "updated_utc": ctx.now_text})
    if found["external_id"]:
        reread_repeat(ctx, found["external_id"])
    else:
        taken = found["stopped_items"]
        bring_back_stopped(ctx, inp.id, None if taken is None else up_to_its_end(ctx, found, json.loads(taken)))
        materialize_series(ctx, inp.id)
    return series_out(ctx, inp.id)


def up_to_its_end(ctx: Ctx, row: dict[str, Any], stopped: list[int]) -> list[int]:
    """Which of the times Stop took a repeat still has: one ended while it was off keeps the later ones put away with
    the rest its end took (24 Dec, the audit: every week to March came back, "until Nov 24" beside them)."""
    ends = ends_of(ctx, row)
    if ends is None:
        return stopped
    dates = {r["id"]: r["occurrence_date"] for r in rows(ctx.conn, "SELECT id, occurrence_date FROM items WHERE "
                                                          "series_id = ?", [row["id"]])}  # fmt: skip
    late = {i for i in stopped if dates.get(i, "") > ends.isoformat()}
    if late:
        put_by = sorted({*json.loads(row["ended_items"] or "[]"), *late})
        ctx.db.update("series", {"id": row["id"]}, {"ended_items": json.dumps(put_by)})
    return [i for i in stopped if i not in late]


def bring_back_stopped(ctx: Ctx, series_id: int, taken: list[int] | None) -> None:
    """The times Stop took off a calendar, kept as dropped so its copies stay tied until they're gone, come back on
    Start (8 Nov: they counted as made, and some 17 weeks stayed empty): one whose delete hasn't gone out is simply
    back; one gone from the calendar already is made afresh, and saved there again. Only the ones Stop took
    (`taken`): a time you dropped yourself stays dropped (audit, 12 Nov). None, for a repeat stopped before Friday
    kept them: every dropped time from today on, as it was. One you had worked on is open again, its time in it, and so
    is an ongoing project's week that isn't over (23 Dec, the audit)."""
    only = "" if taken is None else f" AND id IN ({', '.join('?' * len(taken)) or 'NULL'})"
    for row in rows(
        ctx.conn,
        # what Stop took, changed on their own or not; stopped before Friday kept them, the plain ones as before
        "SELECT id FROM items WHERE series_id = ? AND status = 'dropped' "
        "AND (occurrence_date >= ? OR (amount = 'target' AND due_utc > ?))"
        + (" AND detached = 0" if taken is None else "")
        + only,
        [series_id, ctx.today.isoformat(), ctx.now_text, *(taken or [])],
    ):
        unsent = "SELECT 1 FROM event_writes WHERE item_id = ? AND op IN ('delete', 'delete_from') AND done_utc IS NULL"
        if one(ctx.conn, unsent, [row["id"]]) or worked_on(ctx, row["id"]):
            ctx.db.update("items", {"id": row["id"]}, {"status": "todo", "updated_utc": ctx.now_text})
            put_back(ctx, row["id"])  # its delete not sent, or it's there again
        else:
            delete_item(ctx, row["id"])


@query("series_list")
def series_list(ctx: Ctx, inp: Empty) -> list[SeriesRow]:
    """Everything that repeats: what, how often, when next, and where it came from."""
    # Next is an event's first time that isn't over: a past one stays open, as nothing marks it done (24 Dec, the audit:
    # weeks into the term it was the class's first day ever). A to-do's is the oldest one still to do.
    areas = area_names(ctx.conn, ctx.user_id)
    unnamed = hidden_series(ctx.conn, ctx.hidden, ctx.now_utc)  # a hidden calendar's aren't listed
    theirs = {n: at.calendar.name for n, at in places(ctx.conn, ctx.user_id).items() if at.calendar}
    out = []
    for row in rows(ctx.conn, "SELECT * FROM series WHERE user_id = ? ORDER BY id", [ctx.user_id]):
        if row["id"] in unnamed:
            continue
        template = json.loads(row["template"])
        ends = ends_of(ctx, row)
        nxt = one(
            ctx.conn,
            "SELECT id, start_utc, end_utc, COALESCE(start_utc, due_utc, release_utc) AS at FROM items "
            "WHERE series_id = ? "
            "AND status = 'todo' AND (when_kind != 'fixed' OR end_utc > ?) ORDER BY at LIMIT 1",
            [row["id"], ctx.now_text],
        )
        source = one(  # an imported repeat by its event, which stays when its occurrences go
            ctx.conn,
            "SELECT src.name FROM suggestions s JOIN raw_inputs r ON r.id = s.raw_input_id "
            "JOIN sources src ON src.id = r.source_id LEFT JOIN items i ON i.id = s.item_id "
            "WHERE i.series_id = ? OR s.batch = ? LIMIT 1",
            [row["id"], "repeat:" + (row["external_id"] or "").removeprefix("gcal:")],
        )
        if ends is not None and ends < ctx.today:
            continue  # ended: it leaves the list once its last time is past (4 Dec, the user's choice "Remove it")
        out.append(
            SeriesRow(
                id=row["id"],
                title=template.get("title", ""),
                area=areas.get(template.get("area_id")),
                fixed=template.get("when_kind", template.get("when")) == "fixed",  # `add` keeps it as "when"
                pattern=goes(ctx, row) + (imported_times(row) if row["external_id"] else ""),
                next=next_said(ctx, nxt) if nxt and nxt["at"] else None,
                next_id=nxt["id"] if nxt else None,
                rule=its_rule(ctx, row),
                source=source["name"] if source else theirs.get(nxt["id"] if nxt else 0, "you"),
                active=bool(row["active"]),
                external=bool(row["external_id"]),
                min_gap_days=row["min_gap_days"],
                ends=ends.isoformat() if ends else None,
                left=coming(ctx, row) if ends else None,
            )
        )
    return once_each(out)


def once_each(found: list[SeriesRow]) -> list[SeriesRow]:
    """A repeat two calendars have is one row, that of the calendar its times are read from now (24 Dec, the audit:
    with one of them switched off it was listed as off while its weeks came in from the other)."""
    live = {(r.title, r.pattern) for r in found if r.external and r.next}
    last = {(r.title, r.pattern): r.id for r in found if r.external}
    return [
        r
        for r in found
        if not r.external or r.next or ((r.title, r.pattern) not in live and last[r.title, r.pattern] == r.id)
    ]


def next_said(ctx: Ctx, nxt: dict[str, Any]) -> str | None:
    if nxt["start_utc"] and nxt["end_utc"]:
        return starts_local(parse_utc(nxt["start_utc"]), parse_utc(nxt["end_utc"]), ctx.tz)
    return ctx.local(nxt["at"])


DAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")


def attach_to_series(ctx: Ctx, item_id: int, batch: str, no_tag: bool = False) -> None:
    """An accepted instance of a repeating calendar event joins the series mirroring it (made with the first one),
    so the event is one repeating item in To-do and Repeating, while its times still come from the calendar. `no_tag`:
    "No tag" was picked for it, which its repeat keeps for the weeks to come (`imported_fields`)."""
    external = "gcal:" + batch.removeprefix("repeat:")
    series = one(ctx.conn, "SELECT id FROM series WHERE user_id = ? AND external_id = ?", [ctx.user_id, external])
    item = ctx.db.fetch("items", {"id": item_id})
    assert item is not None
    series_id = series["id"] if series else mirror(ctx, item, batch, external, no_tag=no_tag)
    on = format_local(to_local(parse_utc(item["start_utc"] or item["due_utc"]), ctx.tz))[:10]
    taken = one(
        ctx.conn,
        "SELECT MAX(occurrence_n) AS n FROM items WHERE series_id = ? AND occurrence_date = ?",
        [series_id, on],
    )
    n = (taken["n"] or 0) + 1 if taken else 1
    ctx.db.update("items", {"id": item_id}, {"series_id": series_id, "occurrence_date": on, "occurrence_n": n})
    if series and not calendar_rule(ctx, batch):
        # its calendar gave no rule (a Mac app from before they were sent): read again from all its times so far, as
        # the first alone was all `mirror` had (27 Nov: a weekly class seen once read as yearly)
        starts = [
            r[0]
            for r in ctx.conn.execute(
                "SELECT COALESCE(start_utc, due_utc) FROM items WHERE series_id = ? AND status != 'deleted'",
                [series_id],
            )
        ]
        rule = weekdays_rule([format_local(to_local(parse_utc(t), ctx.tz)) for t in starts if t])
        ctx.db.update("series", {"id": series_id}, {"rrule": rule})


def calendar_rule(ctx: Ctx, batch: str) -> str | None:
    """A repeating calendar event's own RRULE, as Google gave it with its instances, or as the device of yours that
    reads that calendar says (commands/cards.py)."""
    for r in ctx.conn.execute(
        "SELECT r.content FROM suggestions s JOIN raw_inputs r ON r.id = s.raw_input_id "
        "WHERE s.user_id = ? AND s.batch = ? ORDER BY r.id DESC",
        [ctx.user_id, batch],
    ):
        with contextlib.suppress(ValueError):
            if rule := json.loads(r[0]).get("recurrence"):
                return str(rule)
    told = "SELECT json_extract(origin, '$.rule') AS rule FROM cards WHERE user_id = ? AND batch = ?"
    return next((r["rule"] for r in rows(ctx.conn, told, [ctx.user_id, batch]) if r["rule"]), None)


def keep_calendar_rules(conn: sqlite3.Connection, user_id: int, rules: dict[str, str], now_text: str) -> None:
    """A calendar's own rule for each of its repeats, by its id, is that repeat's rule, whenever it's sent: one imported
    before it came (a birthday kept as weekly from an older Mac app), or whose rule changed in the calendar (weekly to
    every other week), says it rightly from the next read (27 Nov, the user: "it should apply for all repeated
    events")."""
    for series, rule in rules.items():
        if series and rule:
            conn.execute(
                "UPDATE series SET rrule = ?, updated_utc = ? WHERE user_id = ? AND external_id = ? AND rrule != ?",
                [rule, now_text, user_id, f"gcal:{series}", rule],
            )


def weekdays_rule(starts: list[str]) -> str:
    """A calendar event's repeat when its own rule is unknown (a Mac app from before it sent them), from the times
    seen: a day apart daily, weeks apart weekly on the days seen, a month apart monthly, a whole day seen once
    yearly (27 Nov, a user's notes: every birthday read "Repeats every Tuesday": seen once in the six weeks the Mac
    app sends, a yearly event was taken for a weekly one)."""
    dates = sorted({date.fromisoformat(s[:10]) for s in starts if s})
    if len(dates) < 2:
        # seen once: a whole-day one is a birthday, a holiday, an anniversary; a timed one is taken to be weekly on
        # its day, as a club read over a short window may be seen just once
        all_day = bool(starts) and all(s.endswith("T00:00") for s in starts if s)
        if all_day or not dates:
            return "FREQ=YEARLY"
        return f"FREQ=WEEKLY;BYDAY={DAYS[dates[0].weekday()]}"
    gaps = [(b - a).days for a, b in zip(dates, dates[1:], strict=False)]
    days = sorted({d.weekday() for d in dates})
    if len(days) == 7:
        return "FREQ=DAILY"  # every day of the week seen (weekdays only stay weekly, on those days)
    # by the calendar, not the gap's size: the same date a year apart is yearly, the same day of the month a month
    # apart monthly, and whole weeks apart weekly (27 Nov, the random tests: every 4 weeks, 28 days apart, was read
    # monthly)
    if len({(d.month, d.day) for d in dates}) == 1:
        return "FREQ=YEARLY"
    if len({d.day for d in dates}) == 1 and all(28 <= g <= 31 for g in gaps):
        return "FREQ=MONTHLY"
    if len(days) == 1 and all(g % 7 == 0 for g in gaps):
        every = min(gaps) // 7
        return f"FREQ=WEEKLY{f';INTERVAL={every}' if every > 1 else ''};BYDAY={DAYS[days[0]]}"
    if min(gaps) >= 28:
        return "FREQ=MONTHLY" if min(gaps) <= 31 else "FREQ=YEARLY"
    return "FREQ=WEEKLY;BYDAY=" + ",".join(DAYS[d] for d in days)


def mirror(
    ctx: Ctx, item: dict[str, Any], batch: str, external: str, rule: str | None = None, no_tag: bool = False
) -> int:
    """The series for a calendar event: its first item's fields and the event's repeat (`rule`, when Friday made it
    repeat), for describing. No tag picked (`no_tag`) is kept as said, a null; one nobody chose isn't there at all."""
    starts = [
        json.loads(r[0]).get("start") or json.loads(r[0]).get("due")
        for r in ctx.conn.execute(f"SELECT input FROM {ASKED} WHERE user_id = ? AND batch = ?", [ctx.user_id, batch])
    ]
    template = {k: v for k, v in item.items() if k in TEMPLATE_KEYS and v is not None}
    if no_tag:
        template["area_id"] = None
    if item["start_utc"] and item["end_utc"]:  # for saying its times, even once its occurrences are gone
        template["length_min"] = lasts(parse_utc(item["start_utc"]), parse_utc(item["end_utc"]), ctx.tz)
    first = format_local(to_local(parse_utc(item["start_utc"] or item["due_utc"]), ctx.tz))
    ctx.db.read = as_read(ctx.conn, external)  # one repeat, on whichever of your devices it comes in first
    return ctx.db.insert(
        "series",
        {
            "template": json.dumps(template),
            "zone": ctx.tz,
            "rrule": rule or calendar_rule(ctx, batch) or weekdays_rule(starts),
            "dtstart_local": first,
            "external_id": external,
            "created_utc": ctx.now_text,
            "updated_utc": ctx.now_text,
        },
    )


TEMPLATE_KEYS = ("title", "preset", "area_id", "when_kind", "event_kind", "blocks_time", "amount", "firmness")


# What Friday keeps about an imported repeat that its calendar doesn't: changing them leaves the mirror intact.
OWN_KEYS = {"area", "tags", "preset", "importance", "notes"}


def retag_imported(ctx: Ctx, series_id: int, given: dict[str, Any]) -> SeriesOut:
    values = to_item_values(ctx, given)
    template = json.loads(load_series(ctx, series_id)["template"]) | values
    ctx.db.update("series", {"id": series_id}, {"template": json.dumps(template), "updated_utc": ctx.now_text})
    for r in rows(ctx.conn, "SELECT id FROM items WHERE series_id = ? AND status = 'todo'", [series_id]):
        before = require_item(ctx, r["id"])
        changes = {k: v for k, v in item_to_row(replace(before, **values)).items() if item_to_row(before).get(k) != v}
        ctx.db.update("items", {"id": r["id"]}, changes | {"updated_utc": ctx.now_text})
    return series_out(ctx, series_id)


def is_external(ctx: Ctx, series_id: int) -> bool:
    found = one(ctx.conn, "SELECT external_id FROM series WHERE user_id = ? AND id = ?", [ctx.user_id, series_id])
    return bool(found and found["external_id"])


def refuse_external(ctx: Ctx, series_id: int) -> None:
    if is_external(ctx, series_id):
        raise FieldError("id", "it repeats in your calendar; change it there, or switch the calendar off")


def reread_repeat(ctx: Ctx, external_id: str) -> None:
    """Mark a calendar repeat's instances unread and sync, so its occurrences come in again."""
    batch = "repeat:" + external_id.removeprefix("gcal:")
    for r in ctx.conn.execute(
        "SELECT DISTINCT raw_input_id FROM suggestions WHERE user_id = ? AND batch = ? AND raw_input_id IS NOT NULL",
        [ctx.user_id, batch],
    ).fetchall():
        ctx.db.update("raw_inputs", {"id": r[0]}, {"content_hash": ""})
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "sync_now"}, {"value": json.dumps(ctx.now_text)})


def imported_fields(ctx: Ctx, batch: str, fields: dict[str, Any]) -> dict[str, Any]:
    """A later instance of an imported repeat gets the tag and kind you picked (its exam prep stays exam prep); No tag
    picked, none (24 Dec, the audit: each new week of the class came in under its course's tag again)."""
    found = one(
        ctx.conn,
        "SELECT template FROM series WHERE user_id = ? AND external_id = ?",
        [ctx.user_id, "gcal:" + batch.removeprefix("repeat:")],
    )
    if found is None:
        return {}
    template = json.loads(found["template"])
    out: dict[str, Any] = {}
    if "area_id" in template:
        out["area"] = area_names(ctx.conn, ctx.user_id).get(template["area_id"]) or ""
    if template.get("preset") and fields.get("preset") != "Exam prep":
        out["preset"] = template["preset"]
    return out


def imported_times(row: dict[str, Any]) -> str:
    """An imported repeat's times, like ", 12:20pm–1:10pm", ", due 11:59pm" or ", all day"; its rule holds only days."""
    start, length = row["dtstart_local"][11:16], json.loads(row["template"]).get("length_min")
    if length is None:
        return f", due {clock_time(start)}"
    if length % (24 * 60) == 0 and start == "00:00":
        return ", all day"
    end = (datetime.strptime(start, "%H:%M") + timedelta(minutes=length)).strftime("%H:%M")
    return f", {clock_time(start)}–{clock_time(end)}"
