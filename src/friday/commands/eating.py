"""Tracking your meals (Sleep & meals; off until you turn it on, like sleep): "Eating now" and "Done eating", one tap
each, a meal logged after the fact or skipped, a tap at the wrong time put right, and what Friday makes of them
(`learn/meals.py`): each meal's usual time, length and skips, and the length you take offered for its routine.

A meal goes with that day's routine of its name (Lunch, Dinner): while you eat, the plan holds the routine at now (as
it holds a timed task), so no work is planned over your meal; done eating ticks the routine off, skipping skips it,
and taking a meal back opens it again.

What's learned is offered, never changed without a yes: a routine's length when you take longer or shorter, its window
when you eat well outside it or off its middle, and the meal itself: planned when you have it most days and none is,
no longer planned when you mostly skip it. A rule can say yes ahead for some meals ("Let Friday decide breakfast",
`meal_learned`): each night `decide` applies what's offered for them, as the job.
"""

import json
import re
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Any

from friday.api.commands import (
    Changed,
    MealEditInput,
    MealEndInput,
    MealLengthInput,
    MealLogInput,
    MealPlanInput,
    MealRef,
    MealSkipInput,
    MealStartInput,
    PeriodInput,
    SeriesRef,
)
from friday.api.views import MealChangeOut, MealDayOut, MealLearnedOut, MealOut, MealPlanOut, MealsOut, MealTimeOut
from friday.commands.fields import kind_to_make
from friday.commands.items import edit_from, set_status
from friday.commands.registry import Ctx, command, query, run
from friday.commands.series import create_series, edit_series_from, ends_of, follow_you, load_series, series_stop
from friday.commands.timer import chosen, moment_in, moment_said
from friday.core.db import one, rows
from friday.core.items import FieldError, Item
from friday.core.settings import minutes_of
from friday.core.time import (
    UNIT_MIN,
    clock_time,
    format_local,
    format_utc,
    local_midnight,
    parse_local,
    parse_utc,
    planning_date,
    to_local,
    to_zoned,
)
from friday.learn.meals import (
    GROUPS,
    Learned,
    Meal,
    group_of,
    learn,
    length_changes,
    meal_name,
    most_days,
    nths,
    planned_length,
    usual_of,
)
from friday.planner.store import kv_get, kv_set, load_item, load_settings

SHIFT_OFF_BY = 45  # minutes a usual meal's middle must be off its window's middle (or outside it) to offer moving it
MEAL_ROOM = 45  # a meal Friday starts planning gets a window this far either side of when you have it
PLAN_BELOW, STOP_FROM = 0.4, 0.6  # skipped on fewer days: plan it; on more: stop. In between it stays as it is
LEARN_DAYS = 56  # the last eight weeks teach what's usual
LONGEST_MIN = 4 * 60
FORGOT_MIN = 2 * 60  # Done eating this long after starting was a tap forgotten, not a two-hour meal
PLANNED = ("breakfast", "lunch", "dinner")
# When a meal is yours to eat where no routine of its name says (a breakfast you don't plan): local minutes.
WINDOWS = {"breakfast": (6 * 60, 10 * 60 + 30), "lunch": (11 * 60, 14 * 60 + 30), "dinner": (17 * 60, 21 * 60)}


def tracking(ctx: Ctx) -> None:
    if not ctx.settings["meal_tracking"].on:
        raise FieldError("kind", "Meal tracking is off: turn it on in Insights → Meals")


def moment_of(ctx: Ctx, local: str | None, field: str = "at", ends: dict | None = None) -> int:
    """A phone's tap, a time you chose, or now (18 Dec); `ends`, the meal it ends."""
    return moment_said(ctx, local, field, parse_utc(ends["start_utc"]) if ends else None)


def day_of(ctx: Ctx, moment: int) -> date:
    return planning_date(moment, ctx.tz, ctx.day_start)


def said(ctx: Ctx, moment: int) -> str:
    return clock_time(to_local(moment, ctx.tz))


# A routine that gets a meal ready, by how its name starts: "Pack lunch", "Make breakfast".
PREPARING = re.compile(r"\s*(?:pack|prep|prepare|make|cook|buy)(?:p?ing|ed)?\b", re.IGNORECASE)


def how_near(title: str, kind: str) -> int:
    """How surely a routine named for a meal is the meal, nearest first: "Lunch", then "Lunch with Mira", then
    "Pack lunch", which is the meal only where nothing nearer is (your "Cook dinner" may well be your dinner). 23 Dec,
    the audit: the first one made was taken, so eating lunch ticked off Pack lunch and left Lunch planned."""
    if title.strip().lower() == kind:
        return 0
    return 2 if PREPARING.match(title) else 1


def routine_of(ctx: Ctx, kind: str, day: date) -> dict | None:
    """That day's routine named for the meal (Lunch on Tuesday), if you plan one."""
    named = rows(
        ctx.conn,
        "SELECT * FROM items WHERE user_id = ? AND preset = 'Routine' AND series_id IS NOT NULL "
        "AND occurrence_date = ? AND lower(title) LIKE ? ORDER BY id",
        [ctx.user_id, day.isoformat(), f"%{kind}%"],
    )
    return min(named, key=lambda row: how_near(row["title"], kind), default=None)


def open_routine(ctx: Ctx, kind: str, day: date) -> int | None:
    routine = routine_of(ctx, kind, day)
    return int(routine["id"]) if routine and routine["status"] == "todo" else None


def tick_off(ctx: Ctx, item_id: int | None, status: str, at: int) -> int | None:
    """The meal's routine done (eaten) or skipped, so the plan stops holding time for it."""
    routine = one(ctx.conn, "SELECT status FROM items WHERE id = ?", [item_id]) if item_id else None
    if item_id is None or routine is None or routine["status"] != "todo":
        return None
    set_status(ctx, item_id, status, format_utc(at) if status == "done" else None)
    return item_id


def eating(ctx: Ctx) -> dict | None:
    return one(
        ctx.conn,
        "SELECT * FROM meals WHERE user_id = ? AND skipped = 0 AND start_utc IS NOT NULL AND end_utc IS NULL "
        "ORDER BY start_utc DESC, id DESC LIMIT 1",
        [ctx.user_id],
    )


def in_window(ctx: Ctx, kind: str, moment: int) -> bool:
    """Whether it's that meal's time: its routine's window that day, or (with no routine) the usual hours."""
    routine = routine_of(ctx, kind, day_of(ctx, moment))
    if routine is not None:
        if not (routine["release_utc"] and routine["due_utc"]):
            return False
        return parse_utc(routine["release_utc"]) <= moment <= parse_utc(routine["due_utc"])
    local = to_local(moment, ctx.tz)
    lo, hi = WINDOWS[kind]
    return lo <= local.hour * 60 + local.minute < hi


def kind_at(ctx: Ctx, moment: int) -> str:
    """The meal it's time for (lunch between your lunch routine's 11:30 and 2pm), else a snack."""
    return next((kind for kind in PLANNED if in_window(ctx, kind, moment)), "snack")


def finish(ctx: Ctx, meal: dict, end: int) -> int:
    start = parse_utc(meal["start_utc"])
    if end < start:
        raise FieldError("at", "that's before you started")
    end = max(end, start + 1)  # done within the same minute: a minute's meal (24 Nov: refused as "before")
    end = min(end, start + LONGEST_MIN)
    routine = meal["item_id"] or open_routine(ctx, meal["kind"], date.fromisoformat(meal["date"]))
    ticked = tick_off(ctx, routine, "done", end)
    ctx.db.update("meals", {"id": meal["id"]}, {"end_utc": format_utc(end), "item_id": ticked or meal["item_id"]})
    return end - start


def ended(ctx: Ctx, meal: dict, end: int) -> tuple[int, int | None]:
    """A meal ended by a tap at `end`: its minutes, and its usual length when it was counted as that. A tap hours after
    it began was forgotten when you finished, so the meal is as long as it usually is, not four hours."""
    start = parse_utc(meal["start_utc"])
    if end - start <= FORGOT_MIN:
        return finish(ctx, meal, end), None
    usual = usual_length(ctx, meal["kind"])
    return finish(ctx, meal, min(start + usual, end)), usual


@command("meal_start", affects_plan=True)
def meal_start(ctx: Ctx, inp: MealStartInput) -> Changed:
    """Eating now (or since the time you give); a meal you were still eating finishes as this one starts."""
    tracking(ctx)
    before, forgot = eating(ctx), ""
    moment = moment_of(ctx, inp.at, ends=before)
    if before is not None:
        if parse_utc(before["start_utc"]) >= moment:
            raise FieldError("at", f"you're eating {before['kind']} since then")
        # the same as Done eating tapped late (23 Dec, the audit: last night's dinner, ended by breakfast, was four
        # hours long, and learned from)
        if (usual := ended(ctx, before, moment)[1]) is not None:
            forgot = (f". Your {before['kind']} before it counted as your usual {usual} min, as Done eating wasn't "
                      "tapped; change it in Insights → Meals")  # fmt: skip
    kind = inp.kind or kind_at(ctx, moment)
    day = day_of(ctx, moment)
    routine = open_routine(ctx, kind, day)
    nth = eaten_before(ctx, kind, day, moment) + 1
    ctx.db.insert(
        "meals",
        {"kind": kind, "date": day.isoformat(), "start_utc": format_utc(moment), "item_id": routine,
         "created_utc": ctx.now_text},
    )  # fmt: skip
    return Changed(
        message=f"Eating {'your ' if nth > 1 else ''}{meal_name(kind, nth)} since {said(ctx, moment)}{forgot}"
    )


@command("meal_end", affects_plan=True)
def meal_end(ctx: Ctx, inp: MealEndInput) -> Changed:
    """Done eating (or done at the time you give)."""
    tracking(ctx)
    meal = eating(ctx)
    if meal is None:
        raise FieldError("at", "you aren't eating")
    end = moment_of(ctx, inp.at, ends=meal)
    start = parse_utc(meal["start_utc"])
    # a time you chose is when you finished; a tap, now or as the phone says it was, may be hours late
    minutes, usual = (finish(ctx, meal, end), None) if chosen(inp.at) else ended(ctx, meal, end)
    if usual is not None:
        return Changed(
            message=f"{meal['kind'].capitalize()}: counted as your usual {usual} min (Done eating came "
            f"{(end - start) // 60} h {(end - start) % 60} min after you started); change it in Insights → Meals"
        )
    return Changed(message=f"{meal['kind'].capitalize()}: {minutes} min")


def usual_length(ctx: Ctx, kind: str) -> int:
    """How long this meal usually takes you: what's learned, else its routine's planned length, else half an hour."""
    found = usual_of(learned(ctx), kind)
    if found is not None and found.usual_min:
        return int(found.usual_min)
    planned = planned_routines(ctx).get(kind)
    return planned[0].minutes if planned else 30


@command("meal_log", affects_plan=True)
def meal_log(ctx: Ctx, inp: MealLogInput) -> Changed:
    """A meal you didn't tap, from when you started to when you finished."""
    tracking(ctx)
    start, end = moment_of(ctx, inp.start, "start"), moment_of(ctx, inp.end, "end")
    if not start < end <= start + LONGEST_MIN:
        raise FieldError("end", "a meal ends after it starts, within four hours")
    day = day_of(ctx, start)
    nth = eaten_before(ctx, inp.kind, day, start) + 1
    ticked = tick_off(ctx, open_routine(ctx, inp.kind, day), "done", end)
    ctx.db.insert(
        "meals",
        {"kind": inp.kind, "date": day.isoformat(), "start_utc": format_utc(start), "end_utc": format_utc(end),
         "item_id": ticked, "created_utc": ctx.now_text},
    )  # fmt: skip
    return Changed(message=f"Logged {meal_name(inp.kind, nth)}, {said(ctx, start)} to {said(ctx, end)}")


def eaten_before(ctx: Ctx, kind: str, day: date, moment: int) -> int:
    """How many of this meal you'd eaten that day before `moment`: one before makes this a second dinner."""
    found = one(
        ctx.conn,
        "SELECT count(*) AS n FROM meals WHERE user_id = ? AND kind = ? AND date = ? AND skipped = 0 "
        "AND start_utc IS NOT NULL AND start_utc < ?",
        [ctx.user_id, kind, day.isoformat(), format_utc(moment)],
    )
    return int(found["n"]) if found else 0


@command("meal_skip", affects_plan=True)
def meal_skip(ctx: Ctx, inp: MealSkipInput) -> Changed:
    """A meal you skipped (today, or the day you give); its routine is skipped too."""
    tracking(ctx)
    day = date.fromisoformat(inp.date) if inp.date else ctx.today
    if day > ctx.today:
        raise FieldError("date", "that day hasn't come yet")
    taken = "SELECT 1 FROM meals WHERE user_id = ? AND kind = ? AND date = ?"
    if one(ctx.conn, taken, [ctx.user_id, inp.kind, day.isoformat()]):
        raise FieldError("kind", f"{inp.kind} is already recorded that day")
    ticked = tick_off(ctx, open_routine(ctx, inp.kind, day), "skipped", ctx.now_utc)
    ctx.db.insert(
        "meals",
        {"kind": inp.kind, "date": day.isoformat(), "skipped": 1, "item_id": ticked, "created_utc": ctx.now_text},
    )
    return Changed(message=f"Skipped {inp.kind}")


def meal_row(ctx: Ctx, meal_id: int) -> dict:
    found = one(ctx.conn, "SELECT * FROM meals WHERE user_id = ? AND id = ?", [ctx.user_id, meal_id])
    if found is None:
        raise FieldError("id", f"no meal {meal_id}")
    return found


@command("meal_edit", affects_plan=True)
def meal_edit(ctx: Ctx, inp: MealEditInput) -> Changed:
    """A meal's start or end put right (a tap at the wrong time)."""
    meal = meal_row(ctx, inp.id)
    if meal["skipped"]:
        raise FieldError("id", "a skipped meal has no times")
    # on the clock it was eaten by, as it's shown (19 Dec): a New York lunch edited from Los Angeles
    zone = ctx.zone_written(meal, meal["start_utc"])
    start = moment_in(ctx, inp.start, zone, "start") if inp.start else parse_utc(meal["start_utc"])
    kept_end = parse_utc(meal["end_utc"]) if meal["end_utc"] else None
    end = moment_in(ctx, inp.end, zone, "end") if inp.end else kept_end
    if end is not None and not start < end <= start + LONGEST_MIN:
        raise FieldError("end", "a meal ends after it starts, within four hours")
    changes = {"start_utc": format_utc(start), "date": planning_date(start, zone, ctx.day_start).isoformat()}
    ctx.db.update("meals", {"id": inp.id}, changes | ({"end_utc": format_utc(end)} if end is not None else {}))
    on = lambda moment: clock_time(to_local(moment, zone))  # noqa: E731
    until = f" to {on(end)}" if end is not None else ""
    return Changed(message=f"{meal['kind'].capitalize()} now {on(start)}{until}")


@command("meal_remove", affects_plan=True)
def meal_remove(ctx: Ctx, inp: MealRef) -> Changed:
    """A meal you didn't mean to record; the routine it ticked off is open again, unless another of that meal that
    day still says you had it or skipped it (27 Oct: removing a duplicate lunch reopened the day's Lunch, which then
    showed hours "over" though you'd logged it)."""
    meal = meal_row(ctx, inp.id)
    ctx.db.delete("meals", {"id": inp.id})
    found = routine_of(ctx, meal["kind"], date.fromisoformat(meal["date"]))
    if found is None:
        return Changed(message=f"Removed {meal['kind']}")
    others = rows(
        ctx.conn,
        "SELECT * FROM meals WHERE user_id = ? AND kind = ? AND date = ?",
        [ctx.user_id, meal["kind"], meal["date"]],
    )
    eaten = [m for m in others if not m["skipped"] and m["end_utc"]]
    want = "done" if eaten else "skipped" if any(m["skipped"] for m in others) else "todo"
    if found["status"] != want and found["status"] in ("todo", "done", "skipped"):
        set_status(ctx, found["id"], want, eaten[-1]["end_utc"] if want == "done" else None)
    for m in others:
        if m["item_id"] is None and want != "todo":
            ctx.db.update("meals", {"id": m["id"]}, {"item_id": found["id"]})
    return Changed(message=f"Removed {meal['kind']}")


@dataclass(frozen=True)
class Routine:
    """A meal's repeat, as planned."""

    item: Item  # its next open one
    groups: tuple[str, ...]  # the days it's the meal on: weekdays, weekends or both

    @property
    def minutes(self) -> int:
        """How long the calendar has it: its most, which it's planned at wherever there's room."""
        return (self.item.max_units or self.item.ideal_units or self.item.min_units or 1) * UNIT_MIN


Planned = Mapping[str, list[Routine]]


def planned_routines(ctx: Ctx) -> dict[str, list[Routine]]:
    """Each planned meal's routines, one or two: the one for weekdays first. A breakfast at 7 on weekdays and another at
    10 on weekends are two, each with what's learned on its own days (24 Dec, the audit)."""
    out: dict[str, list[Routine]] = {}
    for kind in PLANNED:
        named = rows(
            ctx.conn,
            "SELECT id, title, series_id, occurrence_date FROM items WHERE user_id = ? AND preset = 'Routine' "
            "AND series_id IS NOT NULL AND status = 'todo' AND occurrence_date >= ? AND lower(title) LIKE ? "
            "ORDER BY occurrence_date, id",
            [ctx.user_id, ctx.today.isoformat(), f"%{kind}%"],
        )
        nearest = min((how_near(r["title"], kind) for r in named), default=0)
        days: dict[str, dict] = {}  # each group's next one
        for r in named:
            if how_near(r["title"], kind) == nearest:
                days.setdefault(group_of(date.fromisoformat(r["occurrence_date"])), r)
        for series in dict.fromkeys(days[g]["series_id"] for g in GROUPS if g in days):
            its = tuple(g for g in GROUPS if g in days and days[g]["series_id"] == series)
            soonest = min((days[g] for g in its), key=lambda r: r["occurrence_date"])
            item = load_item(ctx.conn, soonest["id"], ctx.user_id)
            if item is not None:
                out.setdefault(kind, []).append(Routine(item, its))
    return out


def which_days(routine: Routine, all_of_them: list[Routine]) -> str | None:
    """Which of a meal's two routines is meant, "weekdays" or "weekends"; None for its only one. What's asked says it
    too (24 Dec, the user's answer: the Inbox's question didn't say which it was about)."""
    return routine.groups[0] if len(all_of_them) > 1 else None


def its_days(routine: Routine, all_of_them: list[Routine]) -> str:
    """`which_days`, in a sentence: " on weekdays"."""
    days = which_days(routine, all_of_them)
    return f" on {days}" if days else ""


def meals_follow_you(ctx: Ctx, old_zone: str, zone: str) -> None:
    """A move keeps your meals at their times on your clock (20 Dec, the user's choice "Meals follow me": lunch at
    12:30pm is 12:30pm in Vienna too, not 6:30pm, and Insights doesn't ask to move it). Your meals' routines are found
    as planned_routines finds them (a routine named for a meal); one that ended before today is left as it was."""
    ids = []
    for row in rows(ctx.conn, "SELECT * FROM series WHERE user_id = ? AND external_id IS NULL", [ctx.user_id]):
        template = json.loads(row["template"])
        ended = ends_of(ctx, row)
        named = any(kind in str(template.get("title", "")).lower() for kind in PLANNED)
        if template.get("preset") == "Routine" and named and (ended is None or ended >= ctx.today):
            ids.append(row["id"])
    follow_you(ctx, ids, old_zone, zone)


def recorded(ctx: Ctx, days: int) -> list[Meal]:
    since = (ctx.today - timedelta(days=days)).isoformat()
    found = rows(
        ctx.conn,
        "SELECT * FROM meals WHERE user_id = ? AND date >= ? ORDER BY date, start_utc, id",
        [ctx.user_id, since],
    )
    meals = []
    for r in found:
        # in the zone it was eaten in, start and end alike: lunch at noon in New York was at noon, though Friday has
        # moved since (19 Dec: read in the zone now, usual lunch and the day's popups shifted with every move);
        # zoned, so its length is real across a change of the clocks (12 Nov)
        zone = ctx.zone_written(r, r["start_utc"] or r["end_utc"])
        local = lambda t, z=zone: to_zoned(parse_utc(t), z) if t else None  # noqa: E731
        elsewhere = None if zone == ctx.tz else zone
        meals.append(Meal(r["id"], r["kind"], date.fromisoformat(r["date"]), local(r["start_utc"]),
                          local(r["end_utc"]), bool(r["skipped"]), r["item_id"], elsewhere))  # fmt: skip
    return meals


def learned(ctx: Ctx) -> list[Learned]:
    """What's usual for each meal, from the days that count: a break's only when it counts its meals (30 Nov, a tester:
    "counting meals logged over break into the overall insights"; the user: "two separate switches, one for planning,
    one for counting")."""
    away = not_counted(ctx, "meals")
    return learn([m for m in recorded(ctx, LEARN_DAYS) if not away(m.date)], ctx.settings["meal_tracking"].min_days)


def not_counted(ctx: Ctx, what: str) -> Callable[[date], bool]:
    """Whether a day's meals (`what` "meals") or sleep ("sleep") are left out of what's usual: on a break that doesn't
    count them (its own switch, else your default in Settings → Breaks, off)."""
    from friday.core.vacations import load, on

    breaks = load(ctx.conn, ctx.user_id, ctx.settings["breaks"])

    def left_out(day: date) -> bool:
        vacation = on(day, breaks)
        return vacation is not None and not (vacation.count_meals if what == "meals" else vacation.count_sleep)

    return left_out


@command("meal_use_length", affects_plan=True)
def meal_use_length(ctx: Ctx, inp: MealLengthInput) -> Changed:
    """Plan a meal's routine at the length you take, from today on (what Insights → Meals offers)."""
    planned = planned_routines(ctx).get(inp.kind, [])
    if not planned:
        raise FieldError("kind", f"there's no {inp.kind} routine to change")
    found = length_change(learned(ctx), inp.kind, planned)
    if found is None:
        raise FieldError("kind", f"Friday hasn't learned a different length for {inp.kind}")
    routine, usual = found
    item, length = routine.item, planned_length(usual)  # up to the quarter hour that covers it
    # its most too: a meal is planned at its most wherever there's room (24 Dec, the audit: "Lunch is planned at 30 min
    # from today", and every lunch stayed an hour)
    given: dict[str, Any] = {"ideal_min": length, "max_min": length}
    given["min_min"] = min((item.min_units or 1) * UNIT_MIN, length)
    if item.release_utc and item.due_utc:
        opens = parse_utc(item.release_utc)
        if (
            parse_utc(item.due_utc) - opens < length
        ):  # a window it can't fit in (23 Dec, the audit: 45 min in 12-12:30pm)
            given["due"] = format_local(to_local(opens + length, ctx.tz))
    edit_from(ctx, item, ctx.today.isoformat(), given)
    days = its_days(routine, planned)
    return Changed(
        message=f"{inp.kind.capitalize()} is planned at {length} min{days} from today (you take about {usual})"
    )


def length_change(found: list[Learned], kind: str, planned: list[Routine]) -> tuple[Routine, int] | None:
    """The first of a meal's routines planned at another length than you take on its days, and the length you take."""
    for routine in planned:
        its = [x for x in found if x.group in routine.groups]
        if (took := length_changes(its, {kind: routine.minutes}).get(kind)) is not None:
            return routine, took
    return None


def day_minutes(stored: str, ctx: Ctx, day_start: int) -> int:
    """A stored time as minutes from its planning day's midnight (1am is 25:00)."""
    local = to_local(parse_utc(stored), ctx.tz)
    minute = local.hour * 60 + local.minute
    return minute + 1440 if minute < day_start else minute


def hhmm(minutes: int) -> str:
    return f"{minutes // 60 % 24:02d}:{minutes % 60:02d}"


def time_changes(ctx: Ctx, found: list[Learned], planned: Planned) -> dict[str, tuple[Routine, MealTimeOut]]:
    """Each meal's first routine whose window is well off when you eat on its days, and where it would go. Its other
    one, when that's off too, is asked about once this one is right."""
    out = {}
    for kind, routines in planned.items():
        offers = ((r, time_change(ctx, kind, r, usual_of(found, kind, r.groups))) for r in routines)
        if (first := next(((r, offer) for r, offer in offers if offer is not None), None)) is not None:
            routine, offer = first
            out[kind] = (routine, offer.model_copy(update={"days": which_days(routine, routines)}))
    return out


def time_change(ctx: Ctx, kind: str, routine: Routine, usual: Learned | None) -> MealTimeOut | None:
    """A routine's window moved to sit around your usual time, when it's well off it: the same width, or as wide as the
    meal takes you when that's longer (23 Dec, the audit: 45 minutes never fit in 12 to 12:30pm, so the same 12 to
    12:30pm was offered again after every yes, and applied again each night when Friday decides that meal). One that
    may be at any time of the day gets the room a meal Friday starts planning gets (24 Dec, the audit: "It's planned
    4am-4am", and a yes left it half an hour)."""
    item = routine.item
    if usual is None or usual.usual_start is None or not item.release_utc or not item.due_utc:
        return None
    length = usual.usual_min or routine.minutes
    start = int(usual.usual_start[:2]) * 60 + int(usual.usual_start[3:])
    start += 1440 if start < ctx.day_start else 0
    lo, hi = day_minutes(item.release_utc, ctx, ctx.day_start), day_minutes(item.due_utc, ctx, ctx.day_start)
    hi += 1440 if hi <= lo else 0  # due as the day ends, which is when it starts: 4am is the next one
    if hi - lo >= 1440:
        new_lo, new_hi = start - MEAL_ROOM, start + planned_length(length) + MEAL_ROOM
    else:
        inside = lo <= start and start + length <= hi
        if inside and abs((start + length / 2) - (lo + hi) / 2) < SHIFT_OFF_BY:
            return None
        width = max(hi - lo, planned_length(length))
        new_lo = round((start + length / 2 - width / 2) / UNIT_MIN) * UNIT_MIN
        new_hi = new_lo + width
    if (new_lo, new_hi) == (lo, hi):  # as near as the quarter hours allow already
        return None
    return MealTimeOut(kind=kind, usual_start=usual.usual_start, start=hhmm(lo), end=hhmm(hi),
                       new_start=hhmm(new_lo), new_end=hhmm(new_hi))  # fmt: skip


def mostly_skipped(found: list[Learned], kind: str, planned: list[Routine]) -> list[Routine]:
    """The routines of a meal you mostly skip on the days they're on."""
    usual = ((r, usual_of(found, kind, r.groups)) for r in planned)
    return [r for r, u in usual if u is not None and u.skip_share is not None and u.skip_share >= STOP_FROM]


def plan_offers(found: list[Learned], planned: Planned) -> list[MealPlanOut]:
    """Meals to plan (you have them most days and none is planned) or to stop planning (you mostly skip them)."""
    out = []
    for kind in PLANNED:
        days = None
        if kind in planned:
            skipped = mostly_skipped(found, kind, planned[kind])
            usual = usual_of(found, kind, skipped[0].groups) if skipped else None
            if len(skipped) == 1:  # both skipped: all of it is meant
                days = which_days(skipped[0], planned[kind])
        else:
            usual = usual_of(found, kind)
            if usual is None or usual.skip_share is None or usual.skip_share >= PLAN_BELOW or not usual.usual_start:
                continue
        if usual is not None:
            out.append(MealPlanOut(kind=kind, plan=kind not in planned, usual_start=usual.usual_start,
                                   usual_min=usual.usual_min, days=days))  # fmt: skip
    return out


def from_when(ctx: Ctx, kind: str) -> tuple[date, str]:
    """The first day a meal's new time is for, and that day in words: tomorrow once today's is eaten, skipped or ticked
    off. 23 Dec, the audit: a time accepted at 2:30pm, after lunch, planned a second lunch at 2:30."""
    had = one(ctx.conn, "SELECT 1 AS yes FROM meals WHERE user_id = ? AND kind = ? AND date = ?",
              [ctx.user_id, kind, ctx.today.isoformat()])  # fmt: skip
    routine = routine_of(ctx, kind, ctx.today)
    if had or (routine is not None and routine["status"] != "todo"):
        return ctx.today + timedelta(days=1), "tomorrow"
    return ctx.today, "today"


@command("meal_use_time", affects_plan=True)
def meal_use_time(ctx: Ctx, inp: MealLengthInput) -> Changed:
    """Plan a meal's routine around when you usually eat it, from today on (what Insights → Meals offers)."""
    planned = planned_routines(ctx)
    found = time_changes(ctx, learned(ctx), planned).get(inp.kind)
    if found is None or found[0].item.series_id is None:
        raise FieldError("kind", f"Friday hasn't learned a different time for {inp.kind}")
    routine, offer = found
    item = routine.item
    first = parse_local(load_series(ctx, item.series_id)["dtstart_local"])
    base = first.hour * 60 + first.minute
    lo = int(offer.new_start[:2]) * 60 + int(offer.new_start[3:])
    lo += 1440 if lo < ctx.day_start else 0
    hi = int(offer.new_end[:2]) * 60 + int(offer.new_end[3:])
    width = (hi - lo) % 1440 or 1440
    offsets = {"release_offset_min": lo - base, "due_offset_min": lo - base + width}
    # the time you eat is a time on your clock where you are, so the routine is on it from today (20 Dec: in Vienna,
    # "11am" went into the New York routine as 11am New York, 5pm there, and the offer came back after every answer)
    day, named = from_when(ctx, inp.kind)
    edit_series_from(ctx, item.series_id, day.isoformat(), {}, offsets=offsets, zone=ctx.tz)
    return Changed(
        message=f"{inp.kind.capitalize()} is planned {clock_time(offer.new_start)} to {clock_time(offer.new_end)}"
        f"{its_days(routine, planned[inp.kind])} from {named}"
    )


@command("meal_plan", affects_plan=True)
def meal_plan(ctx: Ctx, inp: MealPlanInput) -> Changed:
    """Plan a meal every day at the time and length you have it, or stop planning it (what Insights → Meals offers).

    One with a routine for weekdays and another for weekends stops on the days you mostly skip it."""
    kind, planned, found = inp.kind, planned_routines(ctx).get(inp.kind, []), learned(ctx)
    if not inp.plan:
        if not planned:
            raise FieldError("plan", f"there's no {kind} routine to stop")
        gone = mostly_skipped(found, kind, planned) or planned
        for routine in gone:
            if routine.item.series_id is not None:
                series_stop(ctx, SeriesRef(id=routine.item.series_id))
        days = its_days(gone[0], planned) if len(gone) < len(planned) else ""
        return Changed(message=f"{kind.capitalize()} is no longer planned{days}")
    if planned:
        raise FieldError("plan", f"{kind} is already planned")
    usual = usual_of(found, kind)
    if usual is None or usual.usual_start is None:
        raise FieldError("plan", f"Friday hasn't learned when you have {kind} yet")
    length = max(UNIT_MIN, round((usual.usual_min or UNIT_MIN) / UNIT_MIN) * UNIT_MIN)
    start = int(usual.usual_start[:2]) * 60 + int(usual.usual_start[3:])
    start += 1440 if start < ctx.day_start else 0
    given = {"title": kind.capitalize(), "preset": kind_to_make(ctx, "Routine"), "min_min": length, "ideal_min": length,
             "max_min": length}  # fmt: skip
    repeat = {"every": "day", "release_offset_min": start - MEAL_ROOM - ctx.day_start,
              "due_offset_min": start + length + MEAL_ROOM - ctx.day_start}  # fmt: skip
    day, named = from_when(ctx, kind)
    create_series(
        ctx, given, repeat | {"dtstart_local": format_local(local_midnight(day) + timedelta(minutes=ctx.day_start))}
    )
    since = "" if named == "today" else f" from {named}"
    return Changed(
        message=f"{kind.capitalize()} is planned around {clock_time(usual.usual_start)}, {length} min, every day{since}"
    )


def decided(settings: Mapping[str, Any]) -> list[str]:
    """The meals your rules leave to Friday ("Let Friday decide breakfast")."""
    named = {m for r in settings["rules"] if r.type == "meal_learned" and r.enabled for m in r.params.get("meals", [])}
    return [kind for kind in PLANNED if kind in named]


def decide(conn: sqlite3.Connection, now_utc: int, user_id: int = 1) -> list[str]:
    """What's learned of the meals Friday decides, applied as the job: planned or no longer, then moved to when you
    eat and planned at the length you take. Once a day, and again when the rule changes; returns what changed."""
    settings = load_settings(conn, user_id)
    kinds = decided(settings)
    if not kinds or not settings["meal_tracking"].on:
        return []
    day = planning_date(now_utc, settings["time"].timezone, minutes_of(settings["time"].day_start))
    key = {"date": day.isoformat(), "meals": kinds}
    if kv_get(conn, "meals_decided", None, user_id) == key:
        return []
    said = []
    do = lambda name, payload: said.append(  # noqa: E731
        run(conn, name, payload, now_utc=now_utc, actor="job", user_id=user_id, provisional=False).result["message"]
    )
    look = lambda: MealsOut(**run(conn, "meals", {}, now_utc=now_utc, user_id=user_id).result)  # noqa: E731
    for offered in look().plans:
        if offered.kind in kinds:
            do("meal_plan", {"kind": offered.kind, "plan": offered.plan})
    for _ in GROUPS:  # a meal's weekday routine and its weekend one, offered one after the other
        for moved in look().times:
            if moved.kind in kinds:
                do("meal_use_time", {"kind": moved.kind})
    for _ in GROUPS:
        for change in look().changes:
            if change.kind in kinds:
                do("meal_use_length", {"kind": change.kind})
    kv_set(conn, "meals_decided", key, user_id)
    return said


def linked(ctx: Ctx, m: Meal) -> Meal:
    """A meal eaten with its day's routine, for the calendar to draw it in the routine's place: the one it ticked off,
    else that day's routine of its name, which a timer may have ticked off first (4 Nov: today's lunch drawn twice)."""
    if m.item_id is not None or m.skipped or m.start is None:
        return m
    routine = routine_of(ctx, m.kind, m.date)
    return replace(m, item_id=int(routine["id"])) if routine else m


def as_days(shown: list[Meal]) -> tuple[list[MealDayOut], MealOut | None, Meal | None]:
    """Meals as the calendar draws them, newest day first, each with its place among its day's of its kind; and the one
    you're eating now (as shown, and as it is)."""
    place = nths(shown)
    days: dict[str, list[MealOut]] = {}
    for m in shown:
        days.setdefault(m.date.isoformat(), []).append(meal_out(m, place.get(m.id, 1)))
    now = next((m for m in reversed(shown) if not m.skipped and m.start and m.end is None), None)
    eating = meal_out(now, place.get(now.id, 1)) if now else None
    return [MealDayOut(date=d, meals=ms) for d, ms in sorted(days.items(), reverse=True)], eating, now


def meals_today(ctx: Ctx) -> MealsOut:
    """Today's meals and the one you're eating, as the meals query has them, for the calendar to draw them in place of
    the routines they ticked off (the iPhone app's week, C145; 11 Dec, the user: "it doesn't show that ive eaten
    breakfast"), and the meal the Now bar offers now, or again, as the meals query does (its Meals & sleep tab, 11 Dec:
    "start and stop meals and sleep from the app"). Nothing learned: that's Insights'."""
    settings = ctx.settings["meal_tracking"]
    if not settings.on:
        return MealsOut(on=False, min_days=settings.min_days)
    running = eating(ctx)
    began = (ctx.today - date.fromisoformat(running["date"])).days if running else 0
    lately = recorded(ctx, max(1, began))  # pragma: no mutate (any days back: only today's, and that one, are kept)
    # one you're still eating whichever day it began, as the Mac shows it (23 Dec, the audit: after the day turned the
    # phone offered breakfast over a dinner still running, with no Done eating)
    shown = [linked(ctx, m) for m in lately if m.date >= ctx.today or (m.start and m.end is None and not m.skipped)]
    days, now_eating, now = as_days(shown)
    days = [d for d in days if d.date >= ctx.today.isoformat()]
    offered = None if now or no_meals_today(ctx) else offer(ctx, {m.kind for m in shown})
    routines = {kind: int(r["id"]) for kind in PLANNED if (r := routine_of(ctx, kind, ctx.today)) is not None}
    return MealsOut(on=True, eating=now_eating, next=offered, again=None if now else again(ctx, shown), days=days,
                    min_days=settings.min_days, routines=routines)  # fmt: skip


def meal_out(m: Meal, nth: int = 1) -> MealOut:
    local = lambda t: format_local(t) if t else None  # noqa: E731
    return MealOut(
        id=m.id, kind=m.kind, date=m.date.isoformat(), start=local(m.start), end=local(m.end), minutes=m.minutes,
        skipped=m.skipped, item_id=m.item_id, nth=nth, zone=m.zone,
    )  # fmt: skip


def again(ctx: Ctx, shown: list[Meal]) -> str | None:
    """The meal you last had today (not a snack): the Now bar offers having another of it (5 Nov: "sometimes i
    have 4 meals (2 dinners)"), so a second dinner isn't tapped as a snack."""
    done = [m for m in shown if m.date == ctx.today and not m.skipped and m.end and m.kind != "snack"]
    return done[-1].kind if done else None  # `shown` is in the order you started them


def unplanned(ctx: Ctx) -> Callable[[date], bool]:
    """Whether a day is on a break that doesn't plan meals: no meal offered (25 Nov, the user: "the banners for 'eating
    now?' should also be removed"), and its meals not learned from (26 Nov: "this should not occur if i chose not to
    record meals and sleep"); a meal started anyway is still shown and ended as any."""
    from friday.core.vacations import load, on

    breaks = load(ctx.conn, ctx.user_id, ctx.settings["breaks"])

    def outside(day: date) -> bool:
        vacation = on(day, breaks)
        return vacation is not None and not vacation.plan_meals

    return outside


def no_meals_today(ctx: Ctx) -> bool:
    return unplanned(ctx)(ctx.today)


def offer(ctx: Ctx, today: set[str]) -> str | None:
    """The meal to offer now: one not yet recorded today whose time it is (and whose routine is still to do)."""
    for kind in PLANNED:
        routine = routine_of(ctx, kind, ctx.today)
        if kind in today or (routine is not None and routine["status"] != "todo"):
            continue
        if in_window(ctx, kind, ctx.now_utc):
            return kind
    return None


@query("meals")
def meals(ctx: Ctx, inp: PeriodInput) -> MealsOut:
    """Your meals of the period (`weeks`, Insights' 2, 4 or 12; two by default), what's usual in it, the meal to offer
    now or the one you're eating; and from the last eight weeks, what Friday learned and the routines worth changing.
    Each figure on the card comes from the days listed under it (30 Nov, the user: "i don't think the averages make
    sense"; "from the period selected above")."""
    settings = ctx.settings["meal_tracking"]
    if not settings.on:
        return MealsOut(on=False, min_days=settings.min_days)
    every = recorded(ctx, max(LEARN_DAYS, inp.weeks * 7))
    shown = [linked(ctx, m) for m in every if m.date > ctx.today - timedelta(days=inp.weeks * 7)]
    days, eating, now = as_days(shown)
    away = not_counted(ctx, "meals")  # a break's meals only when it counts them (30 Nov), as `learned` does
    since = ctx.today - timedelta(days=LEARN_DAYS)
    counted = [m for m in every if m.date >= since and not away(m.date)]
    found = learn(counted, settings.min_days)  # what Friday plans by
    usual = learn([m for m in shown if not away(m.date)], settings.min_days)  # the card's: the days listed
    planned = planned_routines(ctx)
    changes = {kind: change for kind in planned if (change := length_change(found, kind, planned[kind]))}
    return MealsOut(
        on=True,
        eating=eating,
        next=None if now or no_meals_today(ctx) else offer(ctx, {m.kind for m in shown if m.date == ctx.today}),
        again=None if now else again(ctx, shown),
        days=days,
        learned=[MealLearnedOut(**vars(x)) for x in usual],
        known=[MealLearnedOut(**vars(x)) for x in found],
        known_days=most_days(counted),
        weeks=inp.weeks,
        changes=[
            MealChangeOut(
                kind=kind,
                planned_min=routine.minutes,
                usual_min=took,
                new_min=planned_length(took),
                days=which_days(routine, planned[kind]),
            )
            for kind, (routine, took) in changes.items()
        ],  # fmt: skip
        min_days=settings.min_days,
        times=[offer for _, offer in time_changes(ctx, found, planned).values()],
        plans=plan_offers(found, planned),
        decided=decided(ctx.settings),
    )
