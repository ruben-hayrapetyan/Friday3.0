"""Insights (v22): how long things really take by kind, when you get things done, and the totals, over a few weeks."""

import statistics
from collections import defaultdict
from typing import Any

from friday.api.commands import InsightsInput
from friday.api.views import InsightsOut, KindAccuracy, LengthsJudged
from friday.commands.estimates import learns_lengths, timed_to_learn, usual_lengths
from friday.commands.registry import Ctx, query
from friday.core.db import rows
from friday.core.settings import minutes_of
from friday.core.time import UNIT_MIN, clock_time, format_utc, parse_utc, to_local
from friday.core.vacations import on_a_break
from friday.estimate.durations import LEARNED_SOURCES, guessed_in_turn
from friday.estimate.lengths import LATEST
from friday.planner.progress import minutes_by_item

FIRST_HOUR, LAST_HOUR = 8, 23  # the heatmap's columns at least: more when you work earlier, or past midnight
DAYS = ("Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays")


# Meals and habits are part of the day, not work: counted, dinner time came out as your best hours (M16).
NOT_WORK = "('Routine', 'Habit')"


@query("insights")
def insights(ctx: Ctx, inp: InsightsInput) -> InsightsOut:
    """The last few weeks: things finished, hours worked, estimates against actual time by kind, and when you work."""
    since = format_utc(ctx.now_utc - inp.weeks * 7 * 1440)
    on_break = on_a_break(ctx.conn, ctx.user_id, ctx.settings)  # break days don't count (core/vacations.py)
    done = [
        r
        for r in rows(
            ctx.conn,
            "SELECT * FROM completions WHERE user_id = ? AND completed_utc >= ? "
            f"AND coalesce(preset, '') NOT IN {NOT_WORK}",
            [ctx.user_id, since],
        )
        if not on_break(r["completed_utc"])
    ]
    ratios: dict[str, list[float]] = defaultdict(list)
    timed = [r for r in done if r["actual_source"] in LEARNED_SOURCES]  # not the plan's lengths assumed (audit, 8 Nov)
    for r in timed:
        estimate = r["your_estimate_units"] or r["friday_estimate_units"]
        if estimate:
            ratios[r["preset"] or "To-do"].append(r["actual_minutes"] / (estimate * 15))
    all_ratios = [x for xs in ratios.values() for x in xs]
    heat, heat_hours = heatmap(ctx, since)
    return InsightsOut(
        weeks=inp.weeks,
        done=len(done),
        timed=len(timed),
        # all you recorded, finished or not, as the map beside it shows (23 Dec, the audit: "0 h of work recorded" by a
        # map of three hours on a thesis not finished yet)
        hours=round((sum(minutes for _, _, _, minutes in recorded(ctx, since)) + only_said(ctx, timed)) / 60, 1),
        estimate_ratio=round(statistics.median(all_ratios), 2) if all_ratios else None,
        by_kind=[accuracy(kind, xs) for kind, xs in sorted(ratios.items(), key=lambda kv: -len(kv[1]))],
        heat=heat,
        heat_hours=heat_hours,
        best_hours=best_hours(heat, heat_hours),
        lengths=lengths_judged(ctx),
    )


LEARN_FROM = 10  # the first ones timed: a guess from fewer says little of the rule, so they're only learned from
JUDGE_BY = 20  # then this many guessed: with fewer, the share inside the range could be off by more than ten in 100
TYPED_ENOUGH = 5  # lengths you typed, to say how far off yours are


def lengths_judged(ctx: Ctx) -> LengthsJudged | None:
    """How well Friday's lengths do on your own finished work, beside the lengths you typed (24 Dec, change 7): each
    guessed as it would have been then, only from what was timed before it. All you timed lately, whatever the weeks
    shown. Meals and habits are learned from, and not judged: nobody asks how long they take."""
    if not learns_lengths(ctx.conn, ctx.settings, ctx.user_id):
        return None
    timed = timed_to_learn(ctx.conn, ctx.settings, ctx.now_utc, ctx.user_id)[0][-LATEST:]
    work = [i for i, r in enumerate(timed) if r["preset"] not in ("Routine", "Habit")]
    out = LengthsJudged(timed=len(work), need=LEARN_FROM + JUDGE_BY)
    if len(work) < out.need:
        return out
    guesses = guessed_in_turn(timed, usual_lengths(ctx), ctx.settings["estimate"])
    judged = [(timed[i], guess) for i in work[LEARN_FROM:] if (guess := guesses[i]) is not None]
    typed = [(r, r["your_estimate_units"] * UNIT_MIN) for r, _ in judged if r["your_estimate_units"]]
    out.judged, out.typed = len(judged), len(typed)
    if judged:
        out.friday_off = typically_off([(r["actual_minutes"], minutes) for r, (minutes, _) in judged])
        inside = sum(low <= r["actual_minutes"] <= high for r, (_, (low, high)) in judged)
        out.inside = round(inside / len(judged), 2)
    if len(typed) >= TYPED_ENOUGH:
        out.you_off = typically_off([(r["actual_minutes"], minutes) for r, minutes in typed])
    return out


def typically_off(pairs: list[tuple[int, int]]) -> float:
    """How many times too long or too short, the middle one of them: half are closer."""
    return round(statistics.median(max(took / said, said / took) for took, said in pairs), 2)


def accuracy(kind: str, ratios: list[float]) -> KindAccuracy:
    xs = sorted(ratios)
    quartile = (lambda q: xs[min(len(xs) - 1, int(q * len(xs)))]) if len(xs) > 1 else (lambda q: xs[0])
    return KindAccuracy(
        kind=kind,
        n=len(xs),
        median=round(statistics.median(xs), 2),
        low=round(quartile(0.25), 2),
        high=round(quartile(0.75), 2),
    )


def only_said(ctx: Ctx, timed: list[dict[str, Any]]) -> int:
    """Minutes you said finished work took ("It took 3 hours" on Done) beyond its sittings: worked, at hours no map can
    show."""
    sittings = minutes_by_item(ctx.conn, ctx.user_id)
    return sum(max(0, r["actual_minutes"] - sittings.get(r["item_id"], 0)) for r in timed)


def recorded(ctx: Ctx, since: str) -> list[tuple[int, int, str, int]]:
    """Every sitting of work recorded since: its start and end, the zone it was recorded in, and its minutes. Not meals
    or habits, nor on a break. The hours said and the map drawn both read it (and the hours, `only_said`)."""
    on_break = on_a_break(ctx.conn, ctx.user_id, ctx.settings)
    out = []
    for r in rows(
        ctx.conn,
        "SELECT p.start_utc, p.end_utc, p.minutes, p.created_utc FROM progress p JOIN items i ON i.id = p.item_id "
        "WHERE p.user_id = ? "
        f"AND p.start_utc >= ? AND p.end_utc IS NOT NULL AND coalesce(i.preset, '') NOT IN {NOT_WORK}",
        [ctx.user_id, since],
    ):
        if on_break(r["start_utc"]):
            continue
        at, end = parse_utc(r["start_utc"]), parse_utc(r["end_utc"])
        zone = ctx.zone_written(r)  # the clock it was recorded on, after a move too (19 Dec)
        out.append((at, end, zone, r["minutes"] if r["minutes"] is not None else max(0, end - at)))
    return out


def heatmap(ctx: Ctx, since: str) -> tuple[list[list[int]], list[int]]:
    """Minutes of recorded work in each weekday's hours, in local time, added up over the weeks shown. Each real hour
    holds at most 60 (16 Nov: three timers running at once made one hour 3h, "Mon 11pm, 357 min"), and a session counts
    the minutes it recorded, spread over its span (a review's "30 minutes" between 10:45 and 11:45 is 30, not 60).

    Every hour counts (20 Nov, a user's notes: "if your work typically starts before 8 or ends after midnight I feel
    like it should show up"; before, only 8am to 11pm did): an hour before your day starts (4am, say) is the night
    before's, on its row, after 11pm. The columns run from 8am to 11pm, wider where you worked: the hours with them."""
    day_start = minutes_of(ctx.settings["time"].day_start) // 60
    order = [(day_start + i) % 24 for i in range(24)]  # your day's hours, its start first
    hours: dict[tuple[int, int, int], float] = defaultdict(float)  # (local date ordinal, weekday, hour) -> minutes
    for at, end, zone, minutes in recorded(ctx, since):
        share = min(1.0, minutes / (end - at)) if end > at else 1.0
        while at < end:
            local = to_local(at, zone)
            step = min(end - at, 60 - local.minute)
            weekday = (local.weekday() - 1) % 7 if local.hour < day_start else local.weekday()  # the night before's
            hours[(local.toordinal(), weekday, local.hour)] += step * share
            at += step
    full = [[0] * 24 for _ in range(7)]
    for (_, weekday, hour), minutes in hours.items():
        full[weekday][order.index(hour)] += round(min(60.0, minutes))
    worked = [i for i in range(24) if any(full[d][i] for d in range(7))]
    first = min([order.index(FIRST_HOUR), *worked[:1]])
    last = max([order.index(LAST_HOUR), *worked[-1:]])
    return [row[first : last + 1] for row in full], order[first : last + 1]


def best_hours(grid: list[list[int]], hours: list[int]) -> str | None:
    """The two hours on the map with the most work in them, as a sentence; `hours`, each column's hour. The map's, not
    the busiest day's (24 Dec: a day with more in all, spread out, was named above a darker Tuesday afternoon)."""
    total = sum(map(sum, grid))
    if total < 120:
        return None
    twos = ((grid[d][i] + grid[d][i + 1], d, i) for d in range(7) for i in range(len(hours) - 1))
    _, day, at = max(twos, key=lambda two: two[0])
    hour = hours[at]
    start, end = clock_time(f"{hour:02d}:00"), clock_time(f"{(hour + 2) % 24:02d}:00")
    return f"You get the most done on {DAYS[day]}, {start} to {end}."
