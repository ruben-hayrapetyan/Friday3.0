"""Dials, paces and pace periods (DESIGN §17.6). The only place dials turn into per-day factors."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta

from pydantic import BaseModel, ConfigDict, Field

from friday.core.time import WEEKDAYS


class Dials(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    capacity: float = Field(1.0, ge=0.3, le=1.5)
    rest: float = Field(1.0, ge=0.5, le=3.0)
    spread: float = Field(1.0, ge=0.0, le=5.0)
    growth: float = Field(1.0, ge=0.0, le=3.0)


@dataclass(frozen=True)
class DayScales:
    """Factors one day's dials apply to rules and the allocator. Floors and caps are applied by the users."""

    daily_load_threshold: float = 1.0
    deep_run_threshold: float = 1.0
    utilization: float = 1.0
    reserve_free: float = 1.0
    late_night_weight: float = 1.0
    debt_factor: float = 1.0
    even_load_weight: float = 1.0
    open_value_slopes: float = 1.0
    target_weight: float = 1.0
    target_amount: float = 1.0


def scales(dials: Dials) -> DayScales:
    return DayScales(
        daily_load_threshold=dials.capacity,
        deep_run_threshold=dials.capacity,
        utilization=dials.capacity,
        reserve_free=dials.rest,
        late_night_weight=dials.rest,
        debt_factor=dials.rest,
        even_load_weight=dials.spread,
        open_value_slopes=dials.growth,
        target_weight=dials.growth,
        target_amount=dials.growth,
    )


PRIORITIES = {1: 0.4, 2: 0.7, 3: 1.0, 4: 1.3, 5: 1.6}  # an ongoing project's priority: how much of a pace it takes


def priority_weight(priority: int | None) -> float:
    """An ongoing project's priority (1 lowest to 5 highest) as its weight; 3, or none, is the pace as it is."""
    return PRIORITIES.get(priority or 3, 1.0)


def budget_factor(scale: float, weight: float) -> float:
    """A weekly budget's share of a pace: the pace's push (a scale over 1) times the priority's weight, or its cut (a
    scale under 1) divided by it, so a high priority takes more of a push and gives up less on an easy week. Weight 1
    is the pace as it is."""
    if weight == 1:
        return scale
    if scale >= 1:
        return 1 + (scale - 1) * weight
    return max(0.0, 1 - (1 - scale) / weight)


DEFAULT_PACES = {
    "Normal": Dials(),
    "Easy": Dials(capacity=0.6, rest=2.0, spread=3.0, growth=0.0),
    "Push": Dials(capacity=1.2, rest=0.5, spread=1.0, growth=2.0),
}


@dataclass(frozen=True)
class PacePeriod:
    pace_name: str | None  # None means custom dials
    dials: Dials
    start_date: date
    end_date: date | None  # inclusive; None lasts until changed


def period_on(day: date, periods: list[PacePeriod]) -> PacePeriod | None:
    for period in periods:
        if period.start_date <= day and (period.end_date is None or day <= period.end_date):
            return period
    return None


def dials_on(
    day: date,
    periods: list[PacePeriod],
    paces: dict[str, Dials],
    default_pace: str,
    weekly: Mapping[str, str] | None = None,
) -> Dials:
    """A pace you chose for these dates, else that weekday's every week ("easier on Saturdays"), else the default."""
    period = period_on(day, periods)
    if period:
        return period.dials
    name = (weekly or {}).get(WEEKDAYS[day.weekday()])
    # A default that isn't a saved pace (friday.toml's "normal") plans at Normal's dials, not a KeyError in every plan
    return paces[name] if name in paces else paces.get(default_pace, Dials())


def switch_pace(
    periods: list[PacePeriod],
    today: date,
    dials: Dials,
    pace_name: str | None,
    end_date: date | None,
    default_pace: str,
    weekly: Mapping[str, str] | None = None,
) -> list[PacePeriod]:
    """The periods after switching from today on. Switching to the default pace just ends the current one, unless a
    day of it is at another pace every week (`weekly`): then it's kept for those dates like any other pace (23 Dec, the
    audit: with Wednesdays at Easy, "Normal for today" changed nothing). With no end it's never kept: that would
    switch the week's own paces off for good. One with an end leaves the periods that begin later their days after it
    (24 Dec, the audit: Push for today took next week's Easy away)."""
    yesterday = today - timedelta(days=1)
    kept = []
    for period in periods:
        if period.end_date is not None and period.end_date < today:
            kept.append(period)
        elif period.start_date < today:
            kept.append(replace(period, end_date=yesterday))
        elif end_date is not None and period.start_date > today:
            if period.start_date > end_date:
                kept.append(period)
            elif period.end_date is None or period.end_date > end_date:
                kept.append(replace(period, start_date=end_date + timedelta(days=1)))
    if pace_name == default_pace and not week_differs(today, end_date, weekly or {}, default_pace):
        return kept
    return kept + [PacePeriod(pace_name, dials, today, end_date)]


def week_differs(start: date, end: date | None, weekly: Mapping[str, str], default_pace: str) -> bool:
    """Whether a day from `start` to `end` has a pace of its own every week, other than the default."""
    if end is None:
        return False
    days = (start + timedelta(days=n) for n in range(min(7, (end - start).days + 1)))
    return any(weekly.get(WEEKDAYS[d.weekday()], default_pace) != default_pace for d in days)


def pace_label(dials: Dials, paces: dict[str, Dials]) -> str:
    return next((name for name, saved in paces.items() if saved == dials), "Custom")


def adjust_dials(current: Dials, **changes: float | None) -> Dials:
    """The dials in effect with only the given ones changed (`pace --capacity 0.7`)."""
    return Dials.model_validate(current.model_dump() | {k: v for k, v in changes.items() if v is not None})
