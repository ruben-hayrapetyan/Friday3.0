"""Learning from your meals (Sleep & meals → Meals): when you eat each one, for how long, how regularly and how often
you skip it. Pure: no database.

- A meal belongs to the planning day it starts in (a 1am snack is the day before's).
- Each meal's usual start and length are the medians of its eaten days, on weekdays and at weekends apart, once a
  group has `min_days` recorded days (eaten or skipped); the start to the quarter hour. How much the start moves is
  the spread of the middle half of those days.
- A second dinner (5 Nov: "sometimes i have 4 meals (2 dinners)") doesn't move what's usual: each day's first eaten
  one of a meal counts. It is named for its place that day (`nths`, `meal_name`): "second dinner".
- How often you skip it: skipped days over recorded ones. A day with nothing tapped isn't counted: you may just not
  have tapped.
- A meal whose routine is planned 10 minutes or more off the length you take is offered the length you take.
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from statistics import median, quantiles

from friday.core.time import minutes_between

KINDS = ("breakfast", "lunch", "dinner", "snack")
WEEKENDS = (5, 6)  # Saturday, Sunday
GROUPS = ("weekdays", "weekends")  # apart, weekdays first
QUARTER = 15
OFF_BY = 10  # minutes a learned length must differ from the planned one to be worth offering


@dataclass(frozen=True)
class Meal:
    id: int
    kind: str
    date: date  # the planning day
    start: datetime | None  # local, zoned as read (a plain one is a clock time); None when skipped
    end: datetime | None  # local, zoned as read; None while eating or skipped
    skipped: bool = False
    item_id: int | None = None  # the routine it ticked off (Lunch that day), if one
    zone: str | None = None  # the zone it was eaten in, when not Friday's now: its times are that zone's clock (19 Dec)

    @property
    def minutes(self) -> int | None:
        """The real minutes it took, across a change of the clocks too (audit, 12 Nov: read as clock times, a late
        snack the night they went back was an hour short, or no length at all)."""
        if self.start is None or self.end is None:
            return None
        minutes = minutes_between(self.start, self.end)
        return minutes if 0 < minutes <= 4 * 60 else None


@dataclass(frozen=True)
class Learned:
    kind: str
    group: str  # weekdays or weekends
    days: int
    usual_start: str | None
    usual_min: int | None
    start_spread_min: int | None
    skip_share: float | None


def group_of(day: date) -> str:
    return "weekends" if day.weekday() in WEEKENDS else "weekdays"


def minute_of(moment: datetime, day: date) -> int:
    """Minutes from the planning day's midnight: a meal after midnight counts past 24:00, so the median stays right. By
    the clock: lunch at noon is 12:00 the day the clocks change too."""
    return int((moment.replace(tzinfo=None) - datetime.combine(day, datetime.min.time())).total_seconds() // 60)


def clock(minutes: int) -> str:
    rounded = round(minutes / QUARTER) * QUARTER
    return f"{rounded // 60 % 24:02d}:{rounded % 60:02d}"


def by_day(meals: Iterable[Meal]) -> dict[tuple[str, str], dict[date, Meal]]:
    """Each meal's recorded days, weekdays and weekends apart, with the one that counts of each day."""
    by: dict[tuple[str, str], dict[date, Meal]] = {}
    for m in meals:
        days = by.setdefault((m.kind, group_of(m.date)), {})
        if m.date not in days or (days[m.date].skipped and not m.skipped):  # a meal eaten counts over a skip
            days[m.date] = m
    return by


def most_days(meals: Iterable[Meal]) -> int:
    """The recorded days of the meal nearest to being learned: how far it is from `min_days`."""
    return max((len(days) for days in by_day(meals).values()), default=0)


def learn(meals: Iterable[Meal], min_days: int) -> list[Learned]:
    """Each meal's usual start, length, regularity and skips, by weekdays and weekends, where there are enough days."""
    by = by_day(meals)
    out = []
    for kind in KINDS:
        for group in GROUPS:
            days = by.get((kind, group), {})
            if len(days) < min_days:
                continue
            eaten = [m for m in days.values() if not m.skipped and m.start is not None]
            starts = sorted(minute_of(m.start, m.date) for m in eaten if m.start is not None)
            lengths = [n for n in (m.minutes for m in eaten) if n is not None]
            spread = None
            if len(starts) >= 4:
                q1, _, q3 = quantiles(starts, n=4)
                spread = int(q3 - q1)
            out.append(
                Learned(
                    kind=kind,
                    group=group,
                    days=len(days),
                    usual_start=clock(int(median(starts))) if starts else None,
                    usual_min=int(round(median(lengths) / 5) * 5) if lengths else None,
                    start_spread_min=spread,
                    skip_share=round(sum(m.skipped for m in days.values()) / len(days), 2),
                )
            )
    return out


def planned_length(took: int) -> int:
    """The length a meal is planned at for what it takes you: up to the quarter hour that covers it. To the nearest, a
    dinner of 20 minutes was offered 15, less than it takes (20 Nov, a user's screenshot: "Dinner takes you about
    20m. Friday plans 30m. Plan 15m from now on?")."""
    return max(QUARTER, math.ceil(took / QUARTER) * QUARTER)


def usual_of(found: Iterable[Learned], kind: str, groups: Iterable[str] = GROUPS) -> Learned | None:
    """What's learned of a meal on the days of these groups: weekdays where there are enough of them, else weekends.
    For a routine, the groups of the days it's on (24 Dec, the audit: a weekend breakfast was offered the weekdays'
    hours, from Friday evening on)."""
    mine = {x.group: x for x in found if x.kind == kind}
    return next((mine[g] for g in GROUPS if g in groups and g in mine), None)


def length_changes(learned: list[Learned], planned: dict[str, int]) -> dict[str, int]:
    """Meals whose routine (`planned`: minutes, by meal) is 10 minutes or more off what you take, and would be planned
    at another length for it (`planned_length`): the length you take, from the weekdays' days where there are enough,
    else the weekends'. One that fits in what's planned isn't asked about."""
    out = {}
    for kind, minutes in planned.items():
        usual = usual_of([x for x in learned if x.usual_min], kind)
        took = usual.usual_min if usual else None
        if took and abs(took - minutes) >= OFF_BY and planned_length(took) != minutes:
            out[kind] = took
    return out


ORDINALS = ("", "second", "third", "fourth", "fifth")


def began(at: datetime) -> float:
    """When a meal started, in real time for a zoned one: in the hour the clocks repeat, 1:15 after the change came
    after 1:45 before it."""
    return at.timestamp() if at.tzinfo is not None else (at - datetime.min).total_seconds()


def nths(meals: Iterable[Meal]) -> dict[int, int]:
    """Each meal's place among the meals of its kind eaten that day, by when it started: 2 is a second dinner. A
    skipped one is 1, as is a snack: having several of those needs no counting."""
    out: dict[int, int] = {}
    counted: dict[tuple[date, str], int] = {}
    eaten = [m for m in meals if not m.skipped and m.start is not None]
    eaten.sort(key=lambda m: (began(m.start), m.id))  # type: ignore[arg-type]  (each has a start)
    for m in eaten:
        if m.kind == "snack":
            continue
        counted[(m.date, m.kind)] = counted.get((m.date, m.kind), 0) + 1
        out[m.id] = counted[(m.date, m.kind)]
    return out


def meal_name(kind: str, nth: int = 1) -> str:
    """ "dinner", "second dinner", "third dinner"; past the fifth, "dinner 6"."""
    if nth <= 1 or kind == "snack":
        return kind
    return f"{ORDINALS[nth - 1]} {kind}" if nth <= len(ORDINALS) else f"{kind} {nth}"
