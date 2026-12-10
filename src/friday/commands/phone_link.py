"""Friday on your iPhone, the Mac's side (C94, C143–C145, 9 Dec: "making an app to go with this and then somehow linking
it via icloud to the persons friday on their mac"). The phone shows `phone_snapshot`: the Mac's own answers for the
Dock, the Plan page's week, To-do and the Inbox, put together, so nothing on the phone is worked out again or said
differently. What you change there comes back as Friday's own commands, sent by the Mac app's link as actor `phone`
(server/auth.py) with the phone's id for each as its Idempotency-Key: only what registry.PHONE_COMMANDS lists."""

from datetime import timedelta

from friday.api.commands import ItemsInput, RangeInput
from friday.api.types import Empty
from friday.api.views import PhoneCalendar, PhoneSnapshot, PlanOut
from friday.commands.queries import items, now, plan, status
from friday.commands.registry import Ctx, query
from friday.core.calendars import hidden_calendars
from friday.core.time import format_local, format_utc, planning_day_start_utc, to_local
from friday.planner.hidden import calendar_names

VERSION = 1  # the snapshot's shape: raised when a field changes meaning or goes
WEEK_DAYS = 7  # the Plan page's week, from today's start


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
    return PhoneSnapshot(
        version=VERSION,
        made=format_local(to_local(ctx.now_utc, ctx.tz)),
        generation=said.generation,
        plan_id=said.plan_id,
        timezone=ctx.tz,
        day_start=ctx.settings["time"].day_start,
        clock=ctx.settings["clock"],
        today=ctx.today.isoformat(),
        now=now(ctx, Empty()),  # pragma: no mutate (the Dock's question takes no input: None is the same)
        plan=week,
        todos=items(ctx, ItemsInput()),
        decisions=said.decisions,
        badge=len(said.decisions),
        suggestions=said.suggestions,
        timer=said.timer,
        calendars=calendars_of(ctx, week),
        show_past_plan=ctx.settings["calendar_look"].show_past_plan,
        filter=filter_of(ctx),
    )


def calendars_of(ctx: Ctx, week: PlanOut) -> list[PhoneCalendar]:
    """Your calendars, by name: every one Friday reads, painted or hidden in Settings → Calendars, or that the week's
    events come from."""
    look = ctx.settings["calendar_look"]
    hidden = hidden_calendars(look)
    names = (
        calendar_names(ctx.conn, ctx.user_id)
        | set(look.colors)
        | hidden
        | {f.calendar for f in week.fixed if f.calendar}
    )
    ordered = sorted(names, key=str.casefold)
    return [PhoneCalendar(name=n, color=look.colors.get(n), hidden=n in hidden) for n in ordered]


def filter_of(ctx: Ctx) -> str | None:
    found = ctx.settings["categories"].filter
    return found.label if found else None
