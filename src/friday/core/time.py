"""Time: UTC minutes, planning days and weeks, and the scheduler grid.

Inside Friday a moment is an int: minutes since the Unix epoch, in UTC. Storage uses ISO strings ending in Z,
and the API speaks local `YYYY-MM-DDTHH:MM`; both convert here.
"""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import cache, lru_cache
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import numpy as np

UNIT_MIN = 15
MINUTES_PER_DAY = 1440
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
EPOCH = datetime(1970, 1, 1)


@cache
def zone(name: str) -> ZoneInfo:
    return ZoneInfo(name)


@lru_cache(maxsize=65_536)  # the same few hundred moments are read over and over: at every command, for every item
def parse_utc(text: str) -> int:
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        raise ValueError(f"{text!r} has no timezone; stored times end in Z")
    return _naive(moment.astimezone(UTC).replace(tzinfo=None))


@lru_cache(maxsize=65_536)
def format_utc(minutes: int) -> str:
    return (EPOCH + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%MZ")


def _naive(moment: datetime) -> int:
    return (moment - EPOCH) // timedelta(minutes=1)


def to_utc(local: datetime, tz: str) -> int:
    # fold=0 picks the first of two ambiguous times. For a time inside a gap it uses the offset from before
    # the change, which lands after the gap: 02:30 on a spring-forward night becomes 03:30.
    aware = local.replace(tzinfo=zone(tz), fold=0)
    return _naive(aware.astimezone(UTC).replace(tzinfo=None))


def span_to_utc(start: datetime, end: datetime, tz: str) -> tuple[int, int]:
    """A stretch of clock time as UTC minutes. One beginning in the hour the clocks skip moves past the gap whole,
    keeping its length (9 Nov: "2:30am for 1h" on a spring-forward night became 3:30 to 3:30 and was refused as
    ending before it began; it is 3:30 to 4:30 now). One beginning before the gap keeps its clock times, and so do
    whole days (23 Dec, the audit: where the clocks skip midnight, that day's all-day event went on to 1am the next)."""
    start_utc, end_utc = to_utc(start, tz), to_utc(end, tz)
    whole_days = start == local_midnight(start.date()) and end == local_midnight(end.date())
    if to_local(start_utc, tz) != start and end > start and not whole_days:
        end_utc = start_utc + (end - start) // timedelta(minutes=1)
    return start_utc, end_utc


def to_local(minutes: int, tz: str) -> datetime:
    utc = (EPOCH + timedelta(minutes=minutes)).replace(tzinfo=UTC)
    return utc.astimezone(zone(tz)).replace(tzinfo=None)


def to_zoned(minutes: int, tz: str) -> datetime:
    """A moment as the clock in `tz` shows it, keeping its offset: the hour that comes twice when the clocks go back
    is told apart, and two such times take `minutes_between` (1 Nov: done with work at 1:59 before the change and
    to bed at 3:53 after it was read as 1 h 54 min of winding down)."""
    return (EPOCH + timedelta(minutes=minutes)).replace(tzinfo=UTC).astimezone(zone(tz))


def minutes_between(earlier: datetime, later: datetime) -> int:
    """The minutes that went by: real time for zoned clock times, clock time for plain ones."""
    if earlier.tzinfo is not None and later.tzinfo is not None:
        earlier, later = earlier.astimezone(UTC), later.astimezone(UTC)
    return int((later - earlier).total_seconds() // 60)


def utc_minutes(moment: datetime) -> int:
    """A zoned moment as Friday's UTC minutes."""
    return _naive(moment.astimezone(UTC).replace(tzinfo=None))


def parse_local(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M")


def format_local(local: datetime) -> str:
    return local.strftime("%Y-%m-%dT%H:%M")


def _hour_minute(time: str | datetime) -> tuple[int, int]:
    if isinstance(time, datetime):
        return time.hour, time.minute
    hour, minute = map(int, time[-5:].split(":"))
    return hour, minute


def ampm(time: str | datetime) -> str:
    """A time on a 12-hour clock: "14:30" is "2:30pm", "14:00" is "2pm", "00:00" is "12am". Takes "HH:MM", a local
    "YYYY-MM-DDTHH:MM" or a datetime. Words for you use `clock_time`, which follows your choice of clock."""
    hour, minute = _hour_minute(time)
    return f"{(hour - 1) % 12 + 1}{f':{minute:02d}' if minute else ''}{'am' if hour % 24 < 12 else 'pm'}"


def hhmm(time: str | datetime) -> str:
    """A time on a 24-hour clock, with its leading zero: "14:05", "09:30", "00:00"."""
    hour, minute = _hour_minute(time)
    return f"{hour % 24:02d}:{minute:02d}"


# Your clock (settings `clock`, Settings → Appearance → Clock): the one every sentence Friday writes for you uses.
# The registry sets it for each command and query from your settings (commands/registry.py), the planner for the plan
# it assembles; anything else (a test, a script) reads times on the 12-hour clock, Friday's default.
Clock = Literal["12h", "24h"]
CLOCK: ContextVar[Clock] = ContextVar("clock", default="12h")


@contextmanager
def clock_set(clock: Clock) -> Iterator[None]:
    """Words written inside it use `clock`."""
    token = CLOCK.set(clock)
    try:
        yield
    finally:
        CLOCK.reset(token)


def clock_time(time: str | datetime) -> str:
    """A time for you, on your clock: "2:30pm" on the 12-hour clock, "14:30" on the 24-hour one. Only words for you
    use it, never stored times."""
    return hhmm(time) if CLOCK.get() == "24h" else ampm(time)


TIMES = re.compile(r"(?<![\dT:])([01]?\d|2[0-3]):([0-5]\d)(?![\d:]|\s?[ap]m)")  # "8:30pm" is already on 12 hours
# "10pm", "8:30 am", "12am": a time on the 12-hour clock in a sentence (not "7 amps" or "2 pmol")
TWELVE = re.compile(r"(?<![\d:])(1[0-2]|0?[1-9])(?::([0-5]\d))?\s?([ap])m\b", re.IGNORECASE)


def ampm_in(text: str) -> str:
    """A sentence with its 24-hour times ("No work after 22:00") on a 12-hour clock ("No work after 10pm")."""
    return TIMES.sub(lambda m: ampm(f"{int(m[1]):02d}:{m[2]}"), text)


def hhmm_in(text: str) -> str:
    """A sentence with its 12-hour times ("No work after 10pm") on a 24-hour clock ("No work after 22:00"); a
    24-hour time there already ("between 7:30 and 9") stays as it was."""

    def turned(m: re.Match[str]) -> str:
        hour = int(m[1]) % 12 + (12 if m[3].lower() == "p" else 0)
        return f"{hour:02d}:{m[2] or '00'}"

    return TWELVE.sub(turned, text)


def clock_times(text: str) -> str:
    """A sentence with its times on your clock, however it was written: a rule's text, saved as you typed it."""
    return hhmm_in(text) if CLOCK.get() == "24h" else ampm_in(text)


def utc_offset(minutes: int, tz: str) -> timedelta:
    utc = (EPOCH + timedelta(minutes=minutes)).replace(tzinfo=UTC)
    return utc.astimezone(zone(tz)).utcoffset() or timedelta(0)


def local_midnight(day: date) -> datetime:
    return datetime(day.year, day.month, day.day)


def planning_date(minutes: int, tz: str, day_start: int) -> date:
    return (to_local(minutes, tz) - timedelta(minutes=day_start)).date()


def planning_day_start_utc(day: date, tz: str, day_start: int) -> int:
    return to_utc(local_midnight(day) + timedelta(minutes=day_start), tz)


def all_day_dates(start_utc: int, end_utc: int | None, tz: str) -> tuple[date, date] | None:
    """An all-day event's first and last dates (it runs from a local midnight to a later one), else None. It is on
    those dates, as your calendar shows it, whatever hour your day starts: a day that starts at 4am runs to 4am the
    next morning, and an all-day event of tomorrow begins inside it (26 Nov, a tester's notes: Black Friday, the
    27th, in Thursday's brief under "Fixed today")."""
    if end_utc is None:
        return None
    start, end = begins_day(start_utc, tz), begins_day(end_utc, tz)
    if start is None or end is None or end <= start:
        return None
    return start, end - timedelta(days=1)


def begins_day(minutes: int, tz: str) -> date | None:
    """The date a moment begins, if it does: midnight, or 1am the one day a year the clocks skip midnight (Santiago,
    Cairo, Beirut; 23 Dec, the audit: that day's all-day events were timed ones from 1am)."""
    local = to_local(minutes, tz)
    if (local.hour or local.minute) and minutes != to_utc(local_midnight(local.date()), tz):
        return None
    return local.date()


def event_local(start_utc: int, end_utc: int, tz: str) -> tuple[str, str]:
    """An event's start and end on your clock as the pages and the phone read them: an all-day one from midnight to
    midnight, whatever the clocks do that night."""
    if (dates := all_day_dates(start_utc, end_utc, tz)) is not None:
        return f"{dates[0]}T00:00", f"{dates[1] + timedelta(days=1)}T00:00"
    return format_local(to_local(start_utc, tz)), format_local(to_local(end_utc, tz))


def starts_local(start_utc: int, end_utc: int | None, tz: str) -> str:
    """When an event starts, for a list that says only that: an all-day one's date alone, with no time to say (24 Dec,
    the audit: a holiday was "Fri 12am" in the weekly review and under Repeating). A timed one at midnight keeps it."""
    if (dates := all_day_dates(start_utc, end_utc, tz)) is not None:
        return dates[0].isoformat()
    return format_local(to_local(start_utc, tz))


def lasts(start_utc: int, end_utc: int, tz: str) -> int:
    """An event's length in minutes for a repeat's other times: whole days are 24 hours each, whichever day the clocks
    change (23 Dec: a whole-day repeat begun on 1 Nov lasted 25 hours every week)."""
    if (dates := all_day_dates(start_utc, end_utc, tz)) is not None:
        return ((dates[1] - dates[0]).days + 1) * 24 * 60
    return end_utc - start_utc


def event_on_day(start_utc: int, end_utc: int | None, day: date, tz: str, day_start: int) -> bool:
    """Whether an event is on a planning day: an all-day one on each of its dates, any other when its time runs into
    the day's hours."""
    if (dates := all_day_dates(start_utc, end_utc, tz)) is not None:
        return dates[0] <= day <= dates[1]
    lo, hi = planning_day_start_utc(day, tz, day_start), planning_day_start_utc(day + timedelta(days=1), tz, day_start)
    return start_utc < hi and (end_utc if end_utc is not None else start_utc + 1) > lo


def event_day(start_utc: int, end_utc: int | None, tz: str, day_start: int) -> date:
    """The planning day an event is on, by its start: an all-day one's first date, any other the day its time starts
    in (1am is the day before's, when days start at 4am)."""
    if (dates := all_day_dates(start_utc, end_utc, tz)) is not None:
        return dates[0]
    return planning_date(start_utc, tz, day_start)


def night_utc(day: date, bedtime: int, tz: str) -> int:
    """Bedtime of the night that begins on planning date `day`; `bedtime` may pass 1440 (after midnight)."""
    return to_utc(local_midnight(day) + timedelta(minutes=bedtime), tz)


def wake_utc(day: date, wake: int, tz: str) -> int:
    """Wake time on the morning after the night that begins on planning date `day`."""
    return to_utc(local_midnight(day + timedelta(days=1)) + timedelta(minutes=wake), tz)


def week_of(day: date, week_start: int) -> int:
    # date.toordinal() is 1 on Monday 0001-01-01.
    return (day.toordinal() - 1 - week_start) // 7


@dataclass(frozen=True)
class GridSpec:
    timezone: str
    day_start: int = 4 * 60
    week_start: int = 0
    horizon_days: int = 14
    fine_days: int = 7
    fine_slot_units: int = 1
    coarse_slot_units: int = 2


@dataclass(frozen=True)
class Slot:
    index: int
    start_utc: int
    end_utc: int
    units: int
    day: int  # planning day counted from now
    date: date  # the calendar date the planning day begins on
    weekday: int  # 0 is Monday
    local_minute: int  # minutes since local midnight of the slot's own calendar day
    day_minute: int  # minutes since local midnight of `date`, so 01:00 the next morning is 1500
    week: int


class Grid:
    """Contiguous slots covering planning days 0 … H−1. Index `S` is the overflow slot."""

    def __init__(self, slots: list[Slot], now_utc: int, horizon_end: int, spec: GridSpec):
        self.slots = tuple(slots)
        self.S = len(slots)
        self.now = now_utc
        self.horizon_end = horizon_end
        self.spec = spec
        self.start = np.array([s.start_utc for s in slots] + [horizon_end], dtype=np.int64)
        self.end = np.array([s.end_utc for s in slots] + [horizon_end], dtype=np.int64)
        self.units = np.array([s.units for s in slots] + [0], dtype=np.int64)
        self.day = np.array([s.day for s in slots] + [-1], dtype=np.int64)
        self.n_days = slots[-1].day + 1 if slots else 0
        self.day_slots: list[list[int]] = [[] for _ in range(self.n_days)]
        self.week_slots: dict[int, list[int]] = {}
        for s in slots:
            self.day_slots[s.day].append(s.index)
            self.week_slots.setdefault(s.week, []).append(s.index)
        self.day_date = [self.slots[ix[0]].date if ix else None for ix in self.day_slots]

    def hours(self, s: int) -> float:
        return int(self.units[s]) * UNIT_MIN / 60

    def slot_at(self, minutes: int) -> int:
        """Index of the slot containing `minutes`, or −1 outside the grid."""
        if not self.slots or minutes < self.slots[0].start_utc or minutes >= self.horizon_end:
            return -1
        return int(np.searchsorted(self.start[: self.S], minutes, side="right")) - 1

    def slots_in(self, lo: int, hi: int) -> list[int]:
        """Slots lying entirely inside [lo, hi)."""
        return [s.index for s in self.slots if s.start_utc >= lo and s.end_utc <= hi]

    def slots_overlapping(self, lo: int, hi: int) -> list[int]:
        return [s.index for s in self.slots if s.start_utc < hi and s.end_utc > lo]

    def contiguous(self, a: int, b: int) -> bool:
        return self.end[a] == self.start[b]


def make_grid(now_utc: int, spec: GridSpec, end_utc: int | None = None) -> Grid:
    """Grid from `now_utc` rounded up to a unit; `end_utc` truncates it (tests, brute force)."""
    first_start = -(-now_utc // UNIT_MIN) * UNIT_MIN
    first_date = planning_date(first_start, spec.timezone, spec.day_start)
    stop = end_utc if end_utc is not None else np.iinfo(np.int64).max
    slots: list[Slot] = []
    for day in range(spec.horizon_days):
        day_date = first_date + timedelta(days=day)
        lo = max(first_start, planning_day_start_utc(day_date, spec.timezone, spec.day_start))
        hi = planning_day_start_utc(day_date + timedelta(days=1), spec.timezone, spec.day_start)
        step_units = spec.fine_slot_units if day < spec.fine_days else spec.coarse_slot_units
        t = lo
        while t < min(hi, stop):
            e = min(t + step_units * UNIT_MIN, hi, stop)
            slots.append(_make_slot(len(slots), t, e, day, day_date, spec))
            t = e
    if not slots:
        raise ValueError("the grid has no slots")
    return Grid(slots, first_start, slots[-1].end_utc, spec)


def _make_slot(index: int, start: int, end: int, day: int, day_date: date, spec: GridSpec) -> Slot:
    if utc_offset(start, spec.timezone) % timedelta(minutes=UNIT_MIN):
        raise ValueError(f"timezone: {spec.timezone} has an offset that isn't a multiple of 15 minutes")
    local = to_local(start, spec.timezone)
    local_minute = local.hour * 60 + local.minute
    return Slot(
        index=index,
        start_utc=start,
        end_utc=end,
        units=(end - start) // UNIT_MIN,
        day=day,
        date=day_date,
        weekday=day_date.weekday(),
        local_minute=local_minute,
        day_minute=local_minute + MINUTES_PER_DAY * (local.date() - day_date).days,
        week=week_of(day_date, spec.week_start),
    )


def device_zone(localtime: str = "/etc/localtime") -> str | None:
    """This machine's time zone, as macOS and Linux keep it: /etc/localtime, a link into the zoneinfo files
    (".../zoneinfo/America/Chicago"); None when it isn't one."""
    import os

    try:
        target = os.path.realpath(localtime)
    except OSError:
        return None
    _, found, name = target.partition("zoneinfo/")
    if not found or not name:
        return None
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return None
    return name
