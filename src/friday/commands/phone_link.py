"""Friday on your iPhone, the Mac's side (C94, C143–C145, 9 Dec: "making an app to go with this and then somehow linking
it via icloud to the persons friday on their mac"). The phone shows `phone_snapshot`: the Mac's own answers for the
Dock, the Plan page's week, To-do and the Inbox, put together, so nothing on the phone is worked out again or said
differently. What you change there comes back as Friday's own commands, sent by the Mac app's link as actor `phone`
(server/auth.py) with the phone's id for each as its Idempotency-Key: only what registry.PHONE_COMMANDS lists."""

import json
from datetime import date, timedelta

from friday.api.commands import Changed, ItemsInput, PeriodInput, PhoneLinkReport, RangeInput, VacationDayInput
from friday.api.types import BlockOut, Empty, ItemOut
from friday.api.views import IPhoneLink, PhoneCalendar, PhonePaint, PhonePaints, PhoneSleep, PhoneSnapshot, PlanOut
from friday.commands.ahead import ahead_events, ahead_repeats, window_end
from friday.commands.calendar import areas, calendar_days, dues
from friday.commands.eating import meals_today
from friday.commands.moving import calendar_targets
from friday.commands.notifying import notifications_of
from friday.commands.queries import items, now, plan, status
from friday.commands.registry import Ctx, command, query
from friday.commands.rules import rule_sentences
from friday.commands.sleeping import sleep
from friday.commands.vacations import vacation_day
from friday.core.calendars import hidden_calendars
from friday.core.db import rows
from friday.core.paints import kind_paints, tag_paints, taken_paints
from friday.core.time import format_local, format_utc, parse_utc, planning_day_start_utc, to_local
from friday.planner.hidden import calendar_names
from friday.planner.store import kv_get

VERSION = 1  # the snapshot's shape: raised when a field changes meaning or goes
WEEK_DAYS = 7  # the Plan page's week, from today's start
PAST_DAYS = 28  # the days before it the phone's calendar goes back to (17 Dec, the owner: "4 weeks back")
DUES_AHEAD = 366  # the deadlines the phone marks: a year ahead, as your calendars are read
LINK_KEY = "iphone_link"  # what the Mac app last said about its link (kv)
STALE_MINUTES = 3  # the Mac app says how its link is going every minute: three missed, it has stopped


@command("phone_link_report", logged=False)  # a reading of the link, like mac_sync's of calendars: nothing to undo
def phone_link_report(ctx: Ctx, inp: PhoneLinkReport) -> Changed:
    """How the Mac app's link to your iPhone is going (C145), as it says when that changes and every minute: linked
    through iCloud, not linked and why, or a round that didn't go through and why. Settings → Phone shows it."""
    kept = kv_get(ctx.conn, LINK_KEY, {}, ctx.user_id) or {}
    linked = inp.state == "linked"
    said = {
        "state": inp.state,
        "said": None if linked else inp.said,
        "at": ctx.now_text,
        "synced": ctx.now_text if linked else kept.get("synced"),  # a round that failed keeps when one last went
    }
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": LINK_KEY}, {"value": json.dumps(said)})
    return Changed(message="Linked" if linked else "Not linked")


def iphone_link_of(ctx: Ctx) -> IPhoneLink | None:
    """The link as the Mac app last said, local times; `stopped` when it hasn't said for STALE_MINUTES. None before
    it ever has (a Friday that doesn't link to an iPhone)."""
    said = kv_get(ctx.conn, LINK_KEY, None, ctx.user_id)
    if not said:
        return None
    at = parse_utc(said["at"])
    return IPhoneLink(
        state="stopped" if ctx.now_utc - at >= STALE_MINUTES else said["state"],
        said=said.get("said"),
        at=format_local(to_local(at, ctx.tz)),
        synced=ctx.local(said.get("synced")),
    )


@query("phone_snapshot")
def phone_snapshot(ctx: Ctx, inp: Empty) -> PhoneSnapshot:
    """What your iPhone shows, as the Mac's pages say it: now and next, the week's plan from today's start, your open
    to-dos, the Inbox with its count, and the timer."""
    return snapshot_of(ctx)


def week_of(ctx: Ctx) -> tuple[int, int]:
    """The Plan page's week for the phone: from the start of your planning day today for WEEK_DAYS days, UTC
    minutes, each end a day's own start (a daylight-saving night's day is 23 or 25 hours)."""
    first = planning_day_start_utc(ctx.today, ctx.tz, ctx.day_start)
    return first, planning_day_start_utc(ctx.today + timedelta(days=WEEK_DAYS), ctx.tz, ctx.day_start)


def snapshot_of(ctx: Ctx) -> PhoneSnapshot:
    said = status(ctx, Empty())  # pragma: no mutate (the status takes no input: None is the same)
    first, last = week_of(ctx)
    week = plan(ctx, RangeInput(start=ctx.local(format_utc(first)), end=ctx.local(format_utc(last)), with_hidden=True))
    # past the week: Friday's plan to the end of its weeks, then your calendars as they are, a year ahead
    ends = ctx.local(format_utc(window_end(ctx.settings, ctx.now_utc)))
    later = plan(ctx, RangeInput(start=ctx.local(format_utc(last)), end=ends, with_hidden=True))
    # before today (17 Dec, the owner: the phone's week strip goes back, "4 weeks back"): the Plan page's own answer
    past_from = ctx.today - timedelta(days=PAST_DAYS)
    earliest = planning_day_start_utc(past_from, ctx.tz, ctx.day_start)
    since = RangeInput(start=ctx.local(format_utc(earliest)), end=ctx.local(format_utc(first)), with_hidden=True)
    past = plan(ctx, since)
    # each day's sleep and break, those days and the plan's weeks, and the deadlines a year ahead, as the Plan page's
    # calendar says them (17 Dec, the user chose its breaks, deadlines and sleep bands for the phone)
    through = date.fromisoformat(ends[:10])
    dates = [past_from + timedelta(days=n) for n in range((through - past_from).days + 1)]
    days = calendar_days(ctx, dates)[0] if ctx.settings["sleep"] is not None else []
    todos = items(ctx, ItemsInput())
    return PhoneSnapshot(
        version=VERSION,
        made=format_local(to_local(ctx.now_utc, ctx.tz)),
        made_utc=ctx.now_text,
        notifications=notifications_of(ctx),  # what the phone tells you, as the Mac does (21 Dec)
        generation=week.generation,  # its plan's: a change of the phone's shows as made once this reaches its answer's
        provisional=week.provisional,  # and once it's a plan made again, not the quick placement meanwhile
        plan_id=said.plan_id,
        timezone=ctx.tz,
        day_start=ctx.settings["time"].day_start,
        clock=ctx.settings["clock"],
        today=ctx.today.isoformat(),
        now=now(ctx, Empty()),  # pragma: no mutate (the Dock's question takes no input: None is the same)
        plan=week,
        todos=todos,
        decisions=said.decisions,
        badge=len(said.decisions),
        suggestions=said.suggestions,
        timer=said.timer,
        calendars=calendars_of(ctx, [past, week, later]),
        show_past_plan=ctx.settings["calendar_look"].show_past_plan,
        filter=filter_of(ctx),
        alongside=said.alongside,
        meals=meals_today(ctx),
        paints=paints_of(ctx),
        todo_view=ctx.settings["todo_view"],
        look=ctx.settings["look"],
        week_start=ctx.settings["time"].week_start,
        next=next_starts(plan(ctx, RangeInput()).blocks, todos),  # the To-do page's horizon, from now
        done_today=done_today(ctx),
        late=[*said.late_items, *said.slipping],
        calendar_targets=calendar_targets(ctx, Empty()),
        later=later.model_copy(update={"sessions": [], "day_hours": {}}),  # the week has what was done
        past=past,
        past_from=past_from.isoformat(),
        days=days,
        dues=dues(ctx, past_from, ctx.today + timedelta(days=DUES_AHEAD), windows=False),
        break_days=[vacation_day(ctx, VacationDayInput(date=d.date)) for d in days if d.vacation],
        rules=rule_sentences(ctx),
        ahead=ahead_events(ctx, ends[:16]),
        repeats=ahead_repeats(ctx),
        sleep=sleep_of(ctx),
        new_events_to=ctx.settings["gcal"].new_events_to,
    )


def paints_of(ctx: Ctx) -> PhonePaints:
    """Each tag's and kind's paint, as the Mac's pages decide them: tags by the areas query's order, kinds moved off
    the paints your events wear by category or calendar."""
    tags = tag_paints((a.name, a.color) for a in areas(ctx, Empty()))  # pragma: no mutate (the areas take no input)
    worn = taken_paints((c.color for c in ctx.settings["categories"].categories), ctx.settings["calendar_look"].colors)
    return PhonePaints(tags=[PhonePaint(name=n, paint=p) for n, p in tags.items()],
                       kinds=[PhonePaint(name=n, paint=p) for n, p in kind_paints(worn).items()])  # fmt: skip


def next_starts(blocks: list[BlockOut], todos: list[ItemOut]) -> dict[str, str]:
    """Each to-do's next planned start, as the To-do page reads it (web/src/lib/todo.ts `nextBlocks`): its own soonest
    block's, and a project's the soonest of its steps' (the planner plans the steps, never the project)."""
    parent = {i.id: i.parent_id for i in todos}
    out: dict[str, str] = {}
    for block in sorted(blocks, key=lambda b: b.start):
        at: int | None = block.item_id
        for _ in range(32):  # pragma: no mutate (a loop of projects can't be saved; this guards all the same)
            if at is None:
                break
            out.setdefault(str(at), block.start)
            at = parent.get(at)
    return out


def done_today(ctx: Ctx) -> list[ItemOut]:
    """What you finished since your day began: To-do's Show done on the phone."""
    since = format_utc(planning_day_start_utc(ctx.today, ctx.tz, ctx.day_start))
    # SQL reads its words in any case: changing theirs changes nothing (so no mutation of it)
    finished = "SELECT id FROM items WHERE user_id = ? AND status = 'done' AND completed_utc >= ?"  # pragma: no mutate
    done = {r["id"] for r in rows(ctx.conn, finished, [ctx.user_id, since])}
    if not done:
        return []  # none: the done list isn't read at all
    return [i for i in items(ctx, ItemsInput(status="done")) if i.id in done]


def sleep_of(ctx: Ctx) -> PhoneSleep | None:
    """Your sleep for the phone, when you track it: the Now bar's tap, the last week's nights, the nap you're taking."""
    said = sleep(ctx, PeriodInput())
    if not said.on:
        return None
    return PhoneSleep(on=True, next=said.next, up=said.up, ready=said.ready, done=said.done, nights=said.nights[:7],
                      napping=said.napping, usual_nap_min=said.usual_nap_min)  # fmt: skip


def calendars_of(ctx: Ctx, plans: list[PlanOut]) -> list[PhoneCalendar]:
    """Your calendars, by name: every one Friday reads, painted or hidden in Settings → Calendars, or that the phone
    has events of. One switched off leaves it, painted or not, once none of its events are there (23 Dec, the last
    audit: off means off)."""
    look = ctx.settings["calendar_look"]
    hidden = hidden_calendars(look)
    names = (
        calendar_names(ctx.conn, ctx.user_id)
        | ((set(look.colors) | hidden) - calendar_names(ctx.conn, ctx.user_id, read=False))
        | {f.calendar for p in plans for f in p.fixed if f.calendar}
    )
    ordered = sorted(names, key=str.casefold)
    return [PhoneCalendar(name=n, color=look.colors.get(n), hidden=n in hidden) for n in ordered]


def filter_of(ctx: Ctx) -> str | None:
    found = ctx.settings["categories"].filter
    return found.label if found else None
