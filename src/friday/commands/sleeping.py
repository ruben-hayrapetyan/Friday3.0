"""Tracking your sleep (Settings → Schedule, off until you turn it on): one tap each for "Done with work", "Going to
bed", "I'm up" and "Ready to work", a correction for a tap at the wrong time, and what Friday makes of them
(`learn/sleep.py`): the last two weeks of nights, your morning routine and evening wind-down, and learned bedtimes and
wake times offered as a change to your schedule. Naps are `commands/napping.py`; the sleep view shows them too.
"""

import json
from collections.abc import Callable
from datetime import date, datetime, timedelta

from friday.api.commands import Changed, PeriodInput, SleepMarkEditInput, SleepMarkInput, SleepMarkRef, SleepSkipInput
from friday.api.views import SleepAsk, SleepChangeOut, SleepNightOut, SleepOut
from friday.commands.conflicts import minutes, short_nights
from friday.commands.eating import not_counted
from friday.commands.napping import shown as naps_shown
from friday.commands.napping import taking, usual_min, wake
from friday.commands.registry import Ctx, command, query
from friday.commands.timer import chosen, moment_in, moment_said
from friday.core.db import one, rows
from friday.core.items import FieldError
from friday.core.rule_text import days_spoken
from friday.core.time import clock_time, format_local, format_utc, parse_utc, to_local, to_utc, to_zoned
from friday.learn.sleep import WEEKDAYS, Mark, Night, changes, evening_of, learn, night_of, nights_from
from friday.planner.build import night_times
from friday.planner.snapshot import day_overrides
from friday.planner.store import kv_get

SHOWN_DAYS = 14
LEARN_DAYS = 56  # the last eight weeks teach the times
SAID = {"done": "Done with work", "bed": "Good night", "up": "Good morning", "ready": "Ready to work"}
DONE_FROM_H = 4  # "Done with work" is offered from this many hours before your bedtime
DONE_BY_H = 18  # and from 6pm at the latest, however late your bedtime (14 Nov: a late learned bedtime hid it)
DONE_BED_H = 8  # "Going to bed" follows "Done with work" for this long
DONE_UP_H = 4  # or, once this long past it, till your time to be up (an all-nighter done at 7 isn't up at 7:30)
# The day turns an hour after "Going to bed" (4 Dec, the user: "you might have some people with really really bad sleep
# schedules in which case you would probably want to just fix it to say 1 hour after they hit 'gone to bed'"): "I'm up"
# is offered from then, whatever the hour (14 Nov: two hours)
UP_AFTER_H = 1
UP_UNTIL_H = 20  # and no longer: a forgotten tap doesn't keep it showing into the next evening
# A tap is asked about once it's this long past its usual time and still not made (19 Nov: "those messages should
# only come up once the user has not marked it outside of their expected time ... if i hadn't clicked 'ready to
# work' in 2 hours, it should ask")
ASK_AFTER_H = 2


def tracking(ctx: Ctx) -> None:
    if not ctx.settings["sleep_tracking"].on:
        raise FieldError("kind", "sleep tracking is off; turn it on in Settings → Schedule")


def at_utc(ctx: Ctx, local: str | None) -> int:
    return moment_said(ctx, local)  # a phone's tap, a time you chose, or now (18 Dec)


@command("sleep_mark", affects_plan=True)
def sleep_mark(ctx: Ctx, inp: SleepMarkInput) -> Changed:
    """Done with work, going to bed, up, or ready to work: now, or at the time you give."""
    tracking(ctx)
    there = inp.zone if inp.at else None
    moment = moment_in(ctx, inp.at, there) if inp.at and there else at_utc(ctx, inp.at)
    wake(ctx, moment, tap=inp.at is not None and not chosen(inp.at))  # a nap left running ends
    # one filled in for a night elsewhere is written as of then, so it's read on that night's clock (`zone_written`; 24
    # Dec, the audit: the 8am you got up at in New York, filled in from Los Angeles, was 11am there)
    written = format_utc(moment) if there else ctx.now_text
    ctx.db.insert("sleep_marks", {"kind": inp.kind, "at_utc": format_utc(moment), "created_utc": written})
    return Changed(message=f"{SAID[inp.kind]}: {clock_time(to_local(moment, there or ctx.tz))}")


@command("sleep_mark_edit", affects_plan=True)
def sleep_mark_edit(ctx: Ctx, inp: SleepMarkEditInput) -> Changed:
    """A tap at the wrong time, moved to the right one."""
    found = mark_row(ctx, inp.id)
    zone = ctx.zone_written(found, found["at_utc"])  # on the clock it's shown on (19 Dec)
    moment = moment_in(ctx, inp.at, zone)
    ctx.db.update("sleep_marks", {"id": inp.id}, {"at_utc": format_utc(moment)})
    return Changed(message=f"{SAID[found['kind']]} moved to {clock_time(to_local(moment, zone))}")


@command("sleep_mark_remove", affects_plan=True)
def sleep_mark_remove(ctx: Ctx, inp: SleepMarkRef) -> Changed:
    """A tap you didn't mean."""
    found = mark_row(ctx, inp.id)
    ctx.db.delete("sleep_marks", {"id": inp.id})
    # on the clock it was shown on (23 Dec, the audit: 11pm in New York was removed "at 8pm" from Los Angeles)
    shown = to_local(parse_utc(found["at_utc"]), ctx.zone_written(found, found["at_utc"]))
    return Changed(message=f"Removed {SAID[found['kind']].lower()} at {clock_time(shown)}")


@command("sleep_skip")
def sleep_skip(ctx: Ctx, inp: SleepSkipInput) -> Changed:
    """A tap you don't remember: the review stops asking for it."""
    skipped = sorted(set(kv_get(ctx.conn, "sleep_skipped", [], ctx.user_id)) | {f"{inp.date}:{inp.kind}"})
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "sleep_skipped"}, {"value": json.dumps(skipped)})
    return Changed(message="Skipped")


ASKED = {
    "up": "When did you get up?",
    "ready": "When were you ready to work?",
    "done": "When did you stop working for the night?",
    "bed": "When did you go to bed?",
}


def missing(ctx: Ctx, day) -> list[SleepAsk]:
    """The taps a reviewed day is missing: that morning's up and ready, and its night's done with work and bedtime
    once the night is over; not ones you skipped, and none until it's ASK_AFTER_H past its usual time (ready's from
    when you got up, after your usual routine). Each starts from your usual time."""
    if not ctx.settings["sleep_tracking"].on or ctx.settings["sleep"] is None or day > ctx.today:
        return []
    outside = unkept(ctx)
    if outside(day):
        return []
    overrides = day_overrides(ctx.conn, ctx.user_id)
    # as many nights as the sleep page learns from (19 Nov: three days never learned your routine, so ready was always
    # asked for an hour after you got up, whatever your routine was)
    nights = recorded(ctx, max((ctx.today - day).days + 3, LEARN_DAYS))
    skipped = set(kv_get(ctx.conn, "sleep_skipped", [], ctx.user_id))
    last_night, tonight = nights.get(day - timedelta(days=1)), nights.get(day)
    _, wake, _ = night_times(ctx.settings, overrides, day - timedelta(days=1), ctx.tz, ctx.day_start)
    bedtime, _, _ = night_times(ctx.settings, overrides, day, ctx.tz, ctx.day_start)
    up = last_night.up.at if last_night and last_night.up else to_local(wake, ctx.tz)
    learned = learn([n for n in nights.values() if not outside(n.date)], ctx.settings["sleep_tracking"].min_nights)
    bed = tonight.bed.at if tonight and tonight.bed else to_local(bedtime, ctx.tz)
    usual = {
        "up": to_local(wake, ctx.tz),
        "ready": up + timedelta(minutes=learned.routine_min.get(WEEKDAYS[day.weekday()], 60)),
        "done": bed - timedelta(minutes=learned.wind_down_min.get(WEEKDAYS[day.weekday()], 60)),
        "bed": to_local(bedtime, ctx.tz),
    }
    over = day >= ctx.today  # tonight isn't over yet
    has = {
        "up": bool(last_night and last_night.up),
        "ready": bool(last_night and last_night.ready_at),
        "done": bool(tonight and tonight.done_at) or over,
        "bed": bool(tonight and tonight.bed) or over,
    }
    now = to_local(ctx.now_utc, ctx.tz)
    return [
        SleepAsk(kind=kind, date=day.isoformat(), at=format_local(usual[kind]), question=ASKED[kind])  # type: ignore[arg-type]
        for kind in ("up", "ready", "done", "bed")
        if not has[kind]
        and f"{day.isoformat()}:{kind}" not in skipped
        and now >= usual[kind].replace(tzinfo=None) + timedelta(hours=ASK_AFTER_H)  # a tap's time keeps its zone
    ]


def mark_row(ctx: Ctx, mark_id: int) -> dict:
    found = one(ctx.conn, "SELECT * FROM sleep_marks WHERE user_id = ? AND id = ?", [ctx.user_id, mark_id])
    if found is None:
        raise FieldError("id", f"no sleep mark {mark_id}")
    return found


def recorded(ctx: Ctx, days: int) -> dict:
    """The nights of the last `days`, by their evening."""
    since = format_utc(ctx.now_utc - days * 1440)
    # each in the zone it was tapped in: a night in New York keeps its evening and its clock times after Friday moves
    # (19 Dec: read in the zone now, bedtimes, wake times and what's usual shifted with every move)
    zoned = lambda r, t: to_zoned(parse_utc(r[t]), ctx.zone_written(r, r[t]))  # noqa: E731  (the clock it was written on)
    marks = [
        Mark(r["id"], r["kind"], zoned(r, "at_utc"))
        for r in rows(
            ctx.conn,
            "SELECT * FROM sleep_marks WHERE user_id = ? AND at_utc >= ? ORDER BY at_utc",
            [ctx.user_id, since],
        )
    ]
    timed = rows(
        ctx.conn,
        "SELECT start_utc, end_utc, created_utc FROM progress "
        "WHERE user_id = ? AND source = 'timer' AND start_utc >= ?",
        [ctx.user_id, since],
    )
    starts = [zoned(r, "start_utc") for r in timed]
    ends = [zoned(r, "end_utc") for r in timed if r["end_utc"]]
    return nights_from(marks, starts, ctx.day_start, ends)


def usual_night(ctx: Ctx) -> int:
    """Your usual night, as your sleep setting has it (the amount you set up, as it's updated since): the length most
    of its seven nights have, one-off nights left out. The one number a night's sleep is measured against (23 Nov, the
    user: a night was yellow by its own plan, which moved from 6h30 to 8h15, so the color followed no clear rule)."""
    today = to_local(ctx.now_utc, ctx.tz).date()
    lengths = sorted(
        wake - bedtime
        for bedtime, wake, _ in (
            night_times(ctx.settings, {}, today + timedelta(days=n), ctx.tz, ctx.day_start) for n in range(7)
        )
    )
    return lengths[3]  # the middle one: what four or more of the seven share


def planned_min(ctx: Ctx, overrides: dict, evening) -> int:
    bedtime, wake, _ = night_times(ctx.settings, overrides, evening, ctx.tz, ctx.day_start)
    return wake - bedtime


def unkept(ctx: Ctx) -> Callable[[date], bool]:
    """Whether a day is on a break that doesn't keep your sleep: outside sleep tracking, no tap offered or asked for
    and its night not learned from (25 Nov, the user, as for meals; 26 Nov: "this should not occur if i chose not to
    record meals and sleep", the Inbox asking for the break's missed taps and new sleep times)."""
    from friday.core.vacations import load, on

    breaks = load(ctx.conn, ctx.user_id, ctx.settings["breaks"])

    def outside(day: date) -> bool:
        vacation = on(day, breaks)
        return vacation is not None and not vacation.keep_sleep

    return outside


def no_sleep_today(ctx: Ctx) -> bool:
    return unkept(ctx)(ctx.today)


@query("sleep")
def sleep(ctx: Ctx, inp: PeriodInput) -> SleepOut:
    """Your nights, routines and the times Friday has learned, with the tap to offer now.

    Your morning routine and evening wind-down, learned bedtimes and wake times, and the tap that fits: "I'm up" in
    the morning, "Ready to work" after it, "Done with work", then "Going to bed"."""
    tracking_on = ctx.settings["sleep_tracking"]
    if not tracking_on.on or ctx.settings["sleep"] is None:
        return SleepOut(on=False, min_nights=tracking_on.min_nights)
    overrides = day_overrides(ctx.conn, ctx.user_id)
    nights = recorded(ctx, max(LEARN_DAYS, inp.weeks * 7))
    # a break's nights only when it counts its sleep (30 Nov, the user: "two separate switches, one for planning, one
    # for counting")
    away = not_counted(ctx, "sleep")
    since = ctx.today - timedelta(days=LEARN_DAYS)  # what Friday learns: the last eight weeks
    learned = learn([n for n in nights.values() if n.date >= since and not away(n.date)], tracking_on.min_nights)
    found = changes(learned, ctx.settings["sleep"])
    suggested = None
    against: list[str] = []
    if found:
        sleep_now = {d: s.model_dump() for d, s in ctx.settings["sleep"].items()}
        for change in found:
            for day in change.days:
                sleep_now[day][change.field] = change.learned
        suggested = sleep_now
        # Checked against your sleep rule before you take them (29 Oct: learned times must not quietly break a rule)
        for (bed, wake, down, hours, _), days in short_nights(
            sleep_now, ctx.settings["rules"], learned.wind_down_min
        ).items():
            asleep = (minutes(wake) - minutes(bed)) % (24 * 60) - down
            against.append(
                f"{days_spoken(tuple(days))}: bed at {clock_time(bed)} and up at {clock_time(wake)} "
                f"leave {asleep // 60} h "
                f"{asleep % 60:02d} m asleep{' after winding down' if down else ''}, under your {hours:g} h rule"
            )
    now = to_local(ctx.now_utc, ctx.tz)
    shown = sorted(
        (n for n in nights.values() if n.date >= now.date() - timedelta(days=inp.weeks * 7)),
        key=lambda n: n.date,
        reverse=True,
    )
    full = [n.slept_min for n in shown if n.slept_min is not None and not away(n.date)]  # the period's, all (30 Nov)
    this_morning = nights.get(now.date() - timedelta(days=1))
    tonight = nights.get(evening_of(now, ctx.day_start))
    nap = taking(ctx)
    return SleepOut(
        on=True,
        next=None if nap or no_sleep_today(ctx) else offer(ctx, now, nights, overrides, tracking_on.morning_hours),
        up=format_local(this_morning.up.at) if this_morning and this_morning.up else None,
        ready=format_local(this_morning.ready_at) if this_morning and this_morning.ready_at else None,
        nights=[night_out(ctx, overrides, n, away(n.date)) for n in shown],
        average_slept_min=round(sum(full) / len(full)) if full else None,
        weeks=inp.weeks,
        usual_night_min=usual_night(ctx),
        routine_min=learned.routine_min,
        wind_down_min=learned.wind_down_min,
        done=format_local(tonight.done.at) if tonight and tonight.done and not tonight.bed else None,
        changes=[SleepChangeOut(days=list(c.days), field=c.field, now=c.now, learned=c.learned) for c in found],  # type: ignore[arg-type]
        suggested=suggested,
        against=against,
        recorded_nights=learned.nights,
        min_nights=tracking_on.min_nights,
        napping=nap,
        naps=naps_shown(ctx, inp.weeks * 7),  # the period's, as the nights are (1 Dec, a tester's notes)
        usual_nap_min=usual_min(ctx.conn, ctx.now_utc, ctx.user_id),
    )


def turned(ctx: Ctx, now: datetime, overrides: dict) -> bool:
    """With no "Going to bed" tapped, whether last night's day has turned: an hour after the bedtime you set, or at
    the day start (4am) if that's later (3 Dec, a tester in bed at 4:30am: at 4:15, still up, they were asked "Just
    up?"; with "Going to bed" tapped, the day turns an hour after the tap, UP_AFTER_H)."""
    evening = now.date() - timedelta(days=1)
    bedtime, _, _ = night_times(ctx.settings, overrides, evening, ctx.tz, ctx.day_start)
    start = to_utc(datetime.combine(now.date(), datetime.min.time()) + timedelta(minutes=ctx.day_start), ctx.tz)
    return ctx.now_utc >= max(start, bedtime + 60)


def offer(ctx: Ctx, now: datetime, nights: dict, overrides: dict, morning_hours: float) -> str | None:
    """The tap that fits now: up after a night you said you went to bed (from two hours after, whatever the hour), or
    in the morning; ready for a few hours after; in the evening done with work from four hours before your bedtime or
    6pm, whichever is first (not while a timer runs), then bed once you're done, until the day starts. (14 Nov: a user
    whose learned bedtime was late never saw "Done with work", nor "Going to bed" after it; one up at 3:30pm never saw
    "I'm up".)"""
    # the last "Going to bed" with no "I'm up" after it, whichever nights they're counted in (a 5am bed is that
    # day's own night, as the day starts at 4am, and its morning's up is then counted in the night before)
    beds = [n.bed.at.replace(tzinfo=None) for n in nights.values() if n.bed is not None]
    ups = [n.up.at.replace(tzinfo=None) for n in nights.values() if n.up is not None]
    bed = max((b for b in beds if b <= now), default=None)
    asleep = bed is not None and not any(u > bed for u in ups)
    if asleep and bed is not None:
        if now < bed + timedelta(hours=UP_AFTER_H):
            return None  # just gone to bed
        if now < bed + timedelta(hours=UP_UNTIL_H):
            return "up"
    # done with work and not yet to bed, that night (past 4am too: it's still the night before until noon), till you're
    # up, or it's time to be and some hours since (24 Dec, the audit: "Heading to sleep?" all morning, to someone who
    # had fallen asleep, or had said "I'm up"). The phone's says the same (iPhone/Sources/Lists.swift sleepTap)
    current = nights.get(night_of(now, ctx.day_start))
    if current is not None and current.done is not None and current.bed is None:
        done = current.done.at.replace(tzinfo=None)
        _, wake, _ = night_times(ctx.settings, overrides, current.date, ctx.tz, ctx.day_start)
        morning_come = now >= done + timedelta(hours=DONE_UP_H) and ctx.now_utc >= wake
        if now < done + timedelta(hours=DONE_BED_H) and not morning_come and not any(u > done for u in ups):
            return "bed"
    morning = nights.get(now.date() - timedelta(days=1))
    up = morning.up if morning else None
    if up is None and not asleep and turned(ctx, now, overrides) and now.hour < 15:
        return "up"
    if (
        up is not None
        and morning.ready_at is None
        and now < up.at.replace(tzinfo=None) + timedelta(hours=morning_hours)
    ):  # type: ignore[union-attr]
        return "ready"
    evening = evening_of(now, ctx.day_start)
    tonight = nights.get(evening)
    bedtime, _, _ = night_times(ctx.settings, overrides, evening, ctx.tz, ctx.day_start)
    if tonight is not None and tonight.bed is not None:
        return None
    if tonight is not None and tonight.done is not None:
        return "bed"
    working = one(ctx.conn, "SELECT 1 FROM timer WHERE user_id = ?", [ctx.user_id]) is not None
    # 6pm or later on the evening's date, or past midnight into its night
    by_six = (now.date() == evening and now.hour * 60 + now.minute >= DONE_BY_H * 60) or now.date() > evening
    if not working and (ctx.now_utc >= bedtime - DONE_FROM_H * 60 or by_six):
        return "done"
    return None


def night_zone(night: Night) -> str | None:
    """The zone a night was slept in: its taps' (each read in the zone it was tapped in), else its timers'."""
    for at in (m.at for m in (night.bed, night.up, night.ready, night.done) if m):
        return getattr(at.tzinfo, "key", None)
    for at in (night.ready_from_timer, night.done_from_timer):
        if at is not None:
            return getattr(at.tzinfo, "key", None)
    return None


def night_out(ctx: Ctx, overrides: dict, night: Night, left_out: bool = False) -> SleepNightOut:
    local = lambda m: format_local(m.at) if m else None  # noqa: E731
    zone = night_zone(night) or ctx.tz  # its plan on the clock it was slept by (19 Dec)
    bedtime, wake, _ = night_times(ctx.settings, overrides, night.date, zone, ctx.day_start)
    return SleepNightOut(
        planned_bed=format_local(to_local(bedtime, zone)),
        planned_up=format_local(to_local(wake, zone)),
        zone=None if zone == ctx.tz else zone,
        date=night.date.isoformat(),
        bed=local(night.bed),
        up=local(night.up),
        ready=format_local(night.ready_at) if night.ready_at else None,
        ready_timed=night.ready is None and night.ready_from_timer is not None,
        bed_id=night.bed.id if night.bed else None,
        up_id=night.up.id if night.up else None,
        ready_id=night.ready.id if night.ready else None,
        slept_min=night.slept_min,
        planned_min=wake - bedtime,
        routine_min=night.routine_min,
        done=format_local(night.done_at) if night.done_at else None,
        done_timed=night.done is None and night.done_from_timer is not None,
        done_id=night.done.id if night.done else None,
        wind_down_min=night.wind_down_min,
        left_out=left_out,
    )
