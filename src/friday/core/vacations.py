"""Breaks (vacation days, 18 Nov): a run of days off or light.

On a break day repeating events pause (one-off events stay), meals aren't planned unless you say so, tasks of a paused
tag wait. Off: nothing (work due inside is done before it starts). Light: about `work_min` of work a day, yours to
set (19 Nov: "the number of time that you spend total working shouldn't depend on the number of events"); the day
shows a list of what to get done by name, not times (web: the day's line under the break's band). Stored as
`vacations`: "breaks" already names naps and snacks in the code (`web/src/now/breaks.ts`, `snapshot.away`).
"""

import json
import re
import sqlite3
from collections.abc import Container, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, time, timedelta
from typing import Any

from friday.core.db import rows
from friday.core.items import Item
from friday.core.quickadd import MEAL
from friday.core.settings import BreakSettings, Pause, minutes_of
from friday.core.time import event_day, format_utc, parse_utc, planning_date, planning_day_start_utc, to_local

FRIDAY_CALENDAR = "Friday"  # what the pause chooser calls events made here, on no calendar of yours
OWN = (
    "work_min",
    "pause",
    "plan_meals",
    "plan_repeating",
    "keep_sleep",
    "count_meals",
    "count_sleep",
)  # what a break may set for itself, else your defaults


@dataclass(frozen=True)
class Vacation:
    id: int
    name: str
    start: str  # ISO date, the first day
    end: str  # ISO date, the last day (inclusive)
    mode: str  # "off" or "light"
    work_min: int = 120  # Light: about this much work a day
    pause: Pause = Pause()
    plan_meals: bool = False
    plan_repeating: bool = False  # repeating tasks (errands, chores, any to-do that repeats) on its days
    keep_sleep: bool = False
    count_meals: bool = False  # its meals count toward what's usual (Insights, learning), planned or not (30 Nov)
    count_sleep: bool = False  # its nights do, kept or not
    own: frozenset[str] = frozenset()  # which of OWN this break set itself

    @property
    def first(self) -> date:
        return date.fromisoformat(self.start)

    @property
    def last(self) -> date:
        return date.fromisoformat(self.end)

    def covers(self, day: date) -> bool:
        return self.first <= day <= self.last

    @property
    def days(self) -> int:
        return (self.last - self.first).days + 1

    def day_n(self, day: date) -> int:
        return (day - self.first).days + 1

    def dates(self) -> Iterable[date]:
        return (self.first + timedelta(days=n) for n in range(self.days))


def from_row(row: Mapping[str, Any], defaults: BreakSettings) -> Vacation:
    own = frozenset(k for k in OWN if row[k] is not None)
    return Vacation(
        id=row["id"],
        name=row["name"],
        start=row["start_date"],
        end=row["end_date"],
        mode=row["mode"],
        work_min=row["work_min"] if row["work_min"] is not None else defaults.work_min,
        pause=Pause.model_validate(json.loads(row["pause"])) if row["pause"] is not None else defaults.pause,
        plan_meals=bool(row["plan_meals"]) if row["plan_meals"] is not None else defaults.plan_meals,
        plan_repeating=(bool(row["plan_repeating"]) if row["plan_repeating"] is not None else defaults.plan_repeating),
        keep_sleep=bool(row["keep_sleep"]) if row["keep_sleep"] is not None else defaults.keep_sleep,
        count_meals=bool(row["count_meals"]) if row["count_meals"] is not None else defaults.count_meals,
        count_sleep=bool(row["count_sleep"]) if row["count_sleep"] is not None else defaults.count_sleep,
        own=own,
    )


def load(conn: sqlite3.Connection, user_id: int, defaults: BreakSettings) -> tuple[Vacation, ...]:
    found = rows(conn, "SELECT * FROM vacations WHERE user_id = ? ORDER BY start_date, id", [user_id])
    return tuple(from_row(r, defaults) for r in found)


def on(day: date, vacations: Iterable[Vacation]) -> Vacation | None:
    return next((v for v in vacations if v.covers(day)), None)


def pauses(pause: Pause, *, series_id: int | None, calendar: str | None) -> bool:
    """Whether a break with this `pause` pauses an event: only repeats pause; one named in `series_kept` or
    `series_paused` goes its own way; else its calendar decides ("all": every one but those listed; "only": just
    those listed). An event made here, on no calendar, counts as FRIDAY_CALENDAR."""
    if series_id is None:
        return False
    if series_id in pause.series_kept:
        return False
    if series_id in pause.series_paused:
        return True
    if pause.repeating == "all":
        return (calendar or FRIDAY_CALENDAR) not in pause.calendars
    return (calendar or FRIDAY_CALENDAR) in pause.calendars


def day_cap_hours(vacation: Vacation, usual: float) -> float:
    """A break day's most work: none when Off; about the break's time when Light, and never more than your own cap that
    day."""
    if vacation.mode == "off":
        return 0.0
    return min(usual, vacation.work_min / 60)


def item_day(item: Item, tz: str, day_start: int) -> date | None:
    """The planning day an event or a time of a routine is on: an all-day event's is its date, not the day before
    whose hours run to 4am of it (core/time.py `event_day`)."""
    if item.occurrence_date and item.when != "fixed":
        return date.fromisoformat(item.occurrence_date[:10])
    if item.when == "fixed" and item.start_utc:
        return event_day(parse_utc(item.start_utc), parse_utc(item.end_utc) if item.end_utc else None, tz, day_start)
    moment = item.start_utc or item.release_utc
    return planning_date(parse_utc(moment), tz, day_start) if moment else None


def is_meal(item: Item) -> bool:
    return item.preset == "Routine" and item.amount == "elastic" and MEAL.search(item.title) is not None


def is_repeating_task(item: Item) -> bool:
    """A time of a repeating to-do (an errand, a chore, a routine), not an event and not a meal (their own rules)."""
    return item.series_id is not None and item.when != "fixed" and not is_meal(item)


def on_an_off_day(item: Item, vacations: Iterable[Vacation], tz: str, day_start: int) -> bool:
    """A time of a repeating task on a day of an Off break that plans those ("Repeating tasks: Planned as usual"). The
    day has no hours for work, so it needs saying that this isn't the work meant (23 Dec, the audit: a daily errand
    piled up after the break, and read late)."""
    if not is_repeating_task(item):
        return False
    day = item_day(item, tz, day_start)
    vacation = on(day, vacations) if day is not None else None
    return vacation is not None and vacation.mode == "off" and vacation.plan_repeating


def left_out(
    item: Item, vacations: Iterable[Vacation], tz: str, day_start: int, locked: Container[int | None] = ()
) -> bool:
    """Whether a break leaves a to-do out of the plan, and so off its day's list: a meal of a break day unless the
    break plans meals, a time of a repeating task on one unless it plans those (21 Nov: on an Off break a daily
    errand was late all through it, on a Light one on every day's list). One rule for both: the plan and the list
    are one (26 Nov, a tester's notes: a weekly reading due before the break, overdue, was planned on a break day,
    and so in the brief, but not on the day's list). A time of a day before the break, still to do, isn't the
    break's: it is planned and listed like any other work you owe. Nor is one of `locked`, those whose time you locked
    yourself (`locked_ahead`; 24 Dec, the simulated crowd: a dinner locked on a break was planned nowhere, unsaid)."""
    if item.when == "fixed" or item.series_id is None or item.id in locked:
        return False
    day = item_day(item, tz, day_start)
    vacation = on(day, vacations) if day is not None else None
    if vacation is None:
        return False
    return (is_meal(item) and not vacation.plan_meals) or (is_repeating_task(item) and not vacation.plan_repeating)


def locked_ahead(pins: Iterable[tuple[int, str, int]], now_utc: int) -> frozenset[int]:
    """Of pins (what's pinned, its kind, its end), what you locked to a time that isn't over."""
    return frozenset(item_id for item_id, kind, end in pins if kind == "locked" and end > now_utc)


def on_break(
    items: tuple[Item, ...],
    vacations: tuple[Vacation, ...],
    settings: Mapping[str, Any],
    calendars: Mapping[int, str],
    locked: Container[int | None] = (),
) -> tuple[tuple[Item, ...], frozenset[int]]:
    """The items as a break leaves them: each repeat it pauses blocks no time (and is returned, to be drawn paused);
    the to-dos it leaves out (`left_out`) aren't planned."""
    if not vacations:
        return items, frozenset()
    tz, day_start = settings["time"].timezone, minutes_of(settings["time"].day_start)
    out, paused = [], set()
    for item in items:
        if item.when != "fixed":
            if not left_out(item, vacations, tz, day_start, locked):
                out.append(item)
            continue
        day = item_day(item, tz, day_start)
        vacation = on(day, vacations) if day is not None else None
        calendar = calendars.get(item.id) if item.id is not None else None
        if vacation is not None and item.id is not None and pauses(vacation.pause, series_id=item.series_id,
                                                                   calendar=calendar):  # fmt: skip
            paused.add(item.id)
            out.append(replace(item, blocks_time=False))
        else:
            out.append(item)
    return tuple(out), frozenset(paused)


def with_caps(
    overrides: Mapping[date, Mapping[str, Any]],
    vacations: tuple[Vacation, ...],
    usual: Any,
    first: date,
    last: date,
) -> dict[date, dict[str, Any]]:
    """Day overrides with each break day's cap (`usual(day)`: your cap that day without the break), from `first` to
    `last`: the planner's own days only, so a summer-long break costs no more than its weeks ahead."""
    out = {d: dict(v) for d, v in overrides.items()}
    for vacation in vacations:
        day = max(vacation.first, first)
        while day <= min(vacation.last, last):
            extra = (out.get(day, {}).get("break_extra_min") or 0) / 60  # "Work an hour more on Wed" (30 Nov)
            cap = day_cap_hours(vacation, usual(day))
            out.setdefault(day, {})["cap_hours"] = cap if vacation.mode == "off" else min(usual(day), cap + extra)
            day += timedelta(days=1)
    return out


def paused_tags(vacations: tuple[Vacation, ...], first: date, last: date) -> dict[tuple[str, ...], list[str]]:
    """Each set of paused tags, and the break days (ISO) it holds on, from `first` to `last`."""
    out: dict[tuple[str, ...], list[str]] = {}
    for vacation in vacations:
        tags = tuple(sorted(set(vacation.pause.tags)))
        if not tags or vacation.mode == "off":  # Off plans nothing anyway
            continue
        out.setdefault(tags, []).extend(d.isoformat() for d in vacation.dates() if first <= d <= last)
    return {k: v for k, v in out.items() if v}


def break_dates(conn: sqlite3.Connection, user_id: int) -> frozenset[date]:
    """Every day on one of your breaks."""
    out: set[date] = set()
    for r in rows(conn, "SELECT start_date, end_date FROM vacations WHERE user_id = ?", [user_id]):
        day, last = date.fromisoformat(r["start_date"]), date.fromisoformat(r["end_date"])
        while day <= last:
            out.add(day)
            day += timedelta(days=1)
    return frozenset(out)


def break_today(conn: sqlite3.Connection, user_id: int, settings: Mapping[str, Any], today: date) -> Vacation | None:
    """The break today is in, if any."""
    return on(today, load(conn, user_id, settings["breaks"]))


def on_a_break(conn: sqlite3.Connection, user_id: int, settings: Mapping[str, Any]) -> Any:
    """Whether a moment (a stored UTC time) fell on a break day: what learning and Insights leave out (18 Nov: "learning
    and insights should be paused during the break")."""
    dates = break_dates(conn, user_id)
    if not dates:
        return lambda _moment: False
    tz, day_start = settings["time"].timezone, minutes_of(settings["time"].day_start)
    if tz is None:
        return lambda _moment: False
    return lambda moment: moment is not None and planning_date(parse_utc(moment), tz, day_start) in dates


# Suggested breaks (18 Nov: "breaks can both be added and suggested"). Words an all-day event uses for time away.
# An all-day event that says you're away: for students and for people at work (19 Nov: "be highly general. breaks do
# not only apply to schoolchildren but also to working adult").
AWAY = re.compile(
    r"\b(vacation|vacay|holidays?|break|recess|out of (the )?office|ooo|pto|time off|days? off|off work|off sick"
    r"|leave|away|trip|travel(l?ing)?|staycation|honeymoon|sabbatical|furlough|shutdown|long weekend"
    r"|no (school|classes|class)|class(es)? cancell?ed|closed|reading (days?|period|week)|study (days?|week)"
    r"|half[- ]term|thanksgiving|christmas|xmas|new year'?s|personal day|comp day|wellness day|mental health day)\b",
    re.IGNORECASE,
)
LOOK_AHEAD_DAYS = 56  # how far ahead a break is suggested
USUAL_SHARE = 0.6  # a weekday has repeats "usually" when this share of its weeks has some
DECLINED = "breaks_declined"  # kv: the suggestions you said aren't breaks


@dataclass(frozen=True)
class Suggested:
    key: str
    name: str
    start: str
    end: str
    why: str


def suggest(
    conn: sqlite3.Connection, user_id: int, settings: Mapping[str, Any], today: date, declined: Iterable[str] = (),
    hidden: Container[int] = (),
) -> list[Suggested]:  # fmt: skip
    """Breaks Friday would suggest: an all-day event that says you're away ("Vacation", "Out of office", "Spring
    break"), or weekdays ahead where your repeating events stop while they go on before and after. None on days
    already on a break, nor one you said isn't a break, and nothing read from the `hidden` calendars' events."""
    tz, day_start = settings["time"].timezone, minutes_of(settings["time"].day_start)
    if tz is None:
        return []
    taken = break_dates(conn, user_id)
    skip = set(declined)
    last = today + timedelta(days=LOOK_AHEAD_DAYS)
    out: list[Suggested] = []

    def keep(name: str, first: date, end: date, why: str, quiet: bool = False) -> None:
        first = max(first, today)
        if end < first or any(first + timedelta(days=n) in taken for n in range((end - first).days + 1)):
            return
        key = f"break:{first.isoformat()}:{end.isoformat()}"
        # one you declined is asked about by its days still to come once it has begun: still the one you declined
        # (23 Dec, the audit: it came back each morning). Quiet days begin at your next class, so on a day between two
        # of them what's left starts later than today (24 Dec, the audit).
        begun = (quiet or first == today) and any(k <= key and k.endswith(f":{end.isoformat()}") for k in skip)
        if key not in skip and not begun and all(s.key != key for s in out):
            out.append(Suggested(key, name, first.isoformat(), end.isoformat(), why))

    found = rows(
        conn,
        "SELECT id, title, start_utc, end_utc, series_id FROM items WHERE user_id = ? AND when_kind = 'fixed' "
        "AND status IN ('todo', 'done') AND end_utc > ? AND start_utc < ?",  # not a time skipped or dropped
        [user_id, format_utc(planning_day_start_utc(today - timedelta(days=28), tz, day_start)),
         format_utc(planning_day_start_utc(last, tz, day_start))],
    )  # fmt: skip
    repeats: dict[date, int] = {}
    away: list[tuple[date, date, str]] = []
    for r in found:
        if r["id"] in hidden:
            continue
        start, end = to_local(parse_utc(r["start_utc"]), tz), to_local(parse_utc(r["end_utc"]), tz)
        whole_days = start.time() == end.time() == time(0) and end > start
        if whole_days and AWAY.search(r["title"] or ""):  # one-off or repeating (a daily "Winter break")
            away.append((start.date(), end.date() - timedelta(days=1), r["title"].strip()))
        elif r["series_id"] is not None and not whole_days:
            day = planning_date(parse_utc(r["start_utc"]), tz, day_start)
            repeats[day] = repeats.get(day, 0) + 1
    for first, end, title, count in back_to_back(away):
        keep(title, first, end, f"Your calendar says “{title}”" + (f" on {count} days" if count > 1 else ""))
    for first, end in quiet_runs(repeats, today, last):
        keep("Break", first, end, "Your repeating events stop on these days", quiet=True)
    return sorted(out, key=lambda s: s.start)


def back_to_back(away: Iterable[tuple[date, date, str]]) -> list[tuple[date, date, str, int]]:
    """Away days as breaks: events on days in a row, or with only a weekend between, are one break (19 Nov: a break
    often comes as an all-day event each day); named as the first. (first, last, name, on how many days: 1 when one
    event says it all, or the same day is on two of your calendars)."""
    runs: list[tuple[date, date, str, set[tuple[date, date]]]] = []
    for first, end, title in sorted(away):
        if runs:
            was_first, was_end, name, spans = runs[-1]
            between = [was_end + timedelta(days=n) for n in range(1, (first - was_end).days)]
            if first <= was_end + timedelta(days=1) or all(d.weekday() >= 5 for d in between):
                runs[-1] = (was_first, max(was_end, end), name, spans | {(first, end)})
                continue
        runs.append((first, end, title, {(first, end)}))
    return [(first, end, title, days_named(spans)) for first, end, title, spans in runs]


def days_named(spans: set[tuple[date, date]]) -> int:
    if len(spans) == 1:
        return 1
    return len({first + timedelta(days=n) for first, end in spans for n in range((end - first).days + 1)})


def quiet_runs(repeats: Mapping[date, int], today: date, last: date) -> list[tuple[date, date]]:
    """Runs ahead of two or more of your usual repeat days with none, between days that have them: a break the
    calendar shows without naming it (Thanksgiving: Wednesday to Friday without class)."""
    if not repeats:
        return []
    first_seen, last_seen = min(repeats), max(repeats)
    weeks: dict[int, list[bool]] = {}
    day = first_seen
    while day <= last_seen:
        weeks.setdefault(day.weekday(), []).append(repeats.get(day, 0) > 0)
        day += timedelta(days=1)
    usual = {wd for wd, seen in weeks.items() if len(seen) >= 2 and sum(seen) / len(seen) >= USUAL_SHARE}
    out: list[tuple[date, date]] = []
    run: list[date] = []
    day = max(today, first_seen + timedelta(days=1))
    while day <= min(last, last_seen):
        if day.weekday() in usual and not repeats.get(day):
            run.append(day)
        elif day.weekday() in usual:  # a usual day with its repeats: the run ends
            if len(run) >= 2:
                out.append((run[0], run[-1]))
            run = []
        day += timedelta(days=1)
    return out
