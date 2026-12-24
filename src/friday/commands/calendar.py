"""What the calendar draws besides blocks (DESIGN §18.4): day headers, sleep, the time axis and due markers."""

from datetime import date, timedelta

from friday.api.commands import AreaOut, CalendarInput
from friday.api.types import Empty
from friday.api.views import CalendarDay, CalendarOut, DueMarker
from friday.commands.registry import Ctx, query
from friday.commands.vacations import vacation_day_of
from friday.core import vacations as breaks
from friday.core.db import rows
from friday.core.items import FieldError
from friday.core.pace import dials_on, pace_label
from friday.core.settings import bedtime_minutes, minutes_of
from friday.core.time import format_local, format_utc, local_midnight, parse_utc, to_local, to_utc
from friday.planner.build import cap_hours_on, sleep_on
from friday.planner.snapshot import day_overrides, pace_periods


@query("calendar")
def calendar(ctx: Ctx, inp: CalendarInput) -> CalendarOut:
    """Day headers, sleep, the time axis (to the latest core sleep) and due markers for a run of days."""
    if ctx.settings["sleep"] is None:
        raise FieldError("sleep", "not set yet; run `fridayd init`")
    try:
        first = date.fromisoformat(inp.start) if inp.start else ctx.today
    except ValueError as error:  # said on the field, not a crash (audit, 12 Nov)
        raise FieldError("start", f"{inp.start!r} isn't a date like 2026-10-20") from error
    dates = [first + timedelta(days=n) for n in range(inp.days)]
    days, start, end = calendar_days(ctx, dates)
    return CalendarOut(
        now=format_local(to_local(ctx.now_utc, ctx.tz)),
        today=ctx.today.isoformat(),
        axis_start_min=start,
        axis_end_min=min(end, start + 1440),
        days=days,
        dues=dues(ctx, dates[0], dates[-1] + timedelta(1), windows=False),
    )


def calendar_days(ctx: Ctx, dates: list[date]) -> tuple[list[CalendarDay], int, int]:
    """Each day's header, sleep and break, with the earliest wake and the latest start of core sleep (minutes after
    local midnight): the calendar query's, and the phone's for the days it has (17 Dec)."""
    overrides = day_overrides(ctx.conn, ctx.user_id)
    periods = list(pace_periods(ctx.conn, ctx.user_id))
    paces, default = ctx.settings["paces"], ctx.settings["pace"].default
    days, wakes, bedtimes = [], [], []
    found = breaks.load(ctx.conn, ctx.user_id, ctx.settings["breaks"])
    for day in dates:
        evening, morning = sleep_on(ctx.settings, overrides, day), sleep_on(ctx.settings, overrides, day + timedelta(1))
        # the planner's rule for which night a bedtime is (core/settings.py bedtime_minutes): after midnight when it's
        # before the day starts or before you wake. The calendar had its own, before the day starts only, so a 4:30am
        # bedtime (waking at 12:30pm) was drawn as that morning's, a night 32 hours long (3 Dec, a tester)
        bedtime = bedtime_minutes(evening.bedtime, morning.wake, ctx.day_start)
        wakes.append(minutes_of(evening.wake))  # this morning's, by the same weekday rule
        bedtimes.append(bedtime + evening.margin_min)  # the margin can hold work, so it is drawn
        label = pace_label(dials_on(day, periods, paces, default, ctx.settings["pace"].weekly), paces)
        days.append(
            CalendarDay(
                date=day.isoformat(),
                cap_hours=cap_hours_on(ctx.settings, overrides, day),
                pace=None if label == default else label,
                bedtime=at(day, bedtime),
                core=at(day, bedtime + evening.margin_min),
                wake=at(day + timedelta(1), minutes_of(morning.wake)),
                vacation=vacation_day_of(v, day, ctx) if (v := breaks.on(day, found)) else None,
            )
        )
    return days, min(wakes), max(bedtimes)


def at(day: date, minutes: int) -> str:
    return format_local(local_midnight(day) + timedelta(minutes=minutes))


def dues(ctx: Ctx, first: date, last: date, hard_only: bool = False, windows: bool = True) -> list[DueMarker]:
    """Due markers, `first` to the day before `last`; `windows=False` leaves out where a soft repeat's window ends
    (laundry's week isn't a deadline)."""
    lo = to_utc(local_midnight(first), ctx.tz)
    hi = to_utc(local_midnight(last) + timedelta(minutes=ctx.day_start), ctx.tz)  # the end of the last day too
    found = rows(
        ctx.conn,
        "SELECT id, title, due_utc FROM items WHERE user_id = ? AND status = 'todo' AND due_utc BETWEEN ? AND ? "
        + ("AND firmness = 'hard' " if hard_only else "")
        + ("" if windows else "AND (series_id IS NULL OR firmness = 'hard') ")
        + "ORDER BY due_utc",
        [ctx.user_id, format_utc(lo), format_utc(hi)],
    )
    marked = [DueMarker(item_id=r["id"], title=r["title"], due=due_shown(ctx, r["due_utc"])) for r in found]
    return [m for m in marked if first.isoformat() <= m.due[:10] < last.isoformat()]


def due_shown(ctx: Ctx, due_utc: str) -> str:
    """Where a due is marked: one as a planning day starts, where a repeat's window ends, at the end of the day before,
    as every row and card says it (lib/format.ts `when`; 24 Dec, the audit: a problem set due "Mon, end of day" stood
    on Tuesday at 4am, a day more than there was)."""
    local = to_local(parse_utc(due_utc), ctx.tz)
    ends_the_day = local == local_midnight(local.date()) + timedelta(minutes=ctx.day_start)
    return format_local(local_midnight(local.date()) - timedelta(minutes=1) if ends_the_day else local)


@query("areas")
def areas(ctx: Ctx, inp: Empty) -> list[AreaOut]:
    """Every area with its color."""
    found = rows(ctx.conn, "SELECT * FROM areas WHERE user_id = ? ORDER BY name", [ctx.user_id])
    return [AreaOut(id=r["id"], name=r["name"], color=r["color"], archived=bool(r["archived"])) for r in found]
