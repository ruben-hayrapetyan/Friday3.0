"""All of a weekday evening or of a weekend day kept free, by your own hours (24 Dec, the user's answer on Setup's "All
of it": from getting up to bedtime; the rule kept 10am to 11pm, so work came at 8am on a Saturday that was all yours).
The saved rule says so by its amount (core/settings.all_of_it); here it becomes the engine's, for the nights this plan
has: from when the evening starts, or from getting up, until sleep."""

import math
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from typing import Any

from friday.core.settings import RuleSpec, all_of_it, minutes_of
from friday.core.time import UNIT_MIN, WEEKDAYS, to_utc
from friday.engine.problem import Night
from friday.engine.rules import matching_weekdays

NIGHTS_END = "23:59"  # an evening kept this late is kept until you sleep (engine/rules/measures.Reserve)


def as_planned(rule: RuleSpec, nights: Mapping[date, Night], days: Sequence[date], tz: str) -> list[dict[str, Any]]:
    """The rule as the engine takes it. One that keeps all of it is a rule for each length its days have, so a Friday
    evening that goes on later than Monday's is kept to its own end: together they're the one rule, by its name."""
    spec = rule.model_dump(exclude={"enabled"})
    if not all_of_it(rule):
        return [spec]
    start = rule.params["start"] if rule.name == "weekday_evenings" else None
    on = matching_weekdays(rule.params.get("days"), rule.params.get("days_except"))
    longest: dict[int, int] = {}  # each weekday's quarter hours, the most of its days in the plan
    for day in days:
        before, tonight = nights.get(day - timedelta(days=1)), nights.get(day)
        if day.weekday() in on and before is not None and tonight is not None:
            since = before.core[1] if start is None else max(before.core[1], at(day, start, tz))
            units = max(0, math.ceil((tonight.core[0] - since) / UNIT_MIN))
            longest[day.weekday()] = max(longest.get(day.weekday(), 0), units)
    if not longest:
        return [spec]
    by_length: dict[int, list[str]] = {}
    for weekday in sorted(on):  # one past the plan's days, for the days after them that work is shared out over
        by_length.setdefault(longest.get(weekday, max(longest.values())), []).append(WEEKDAYS[weekday])
    window = {} if start is None else {"start": start, "end": NIGHTS_END}
    return [spec | {"params": {"days": those, "free": units} | window} for units, those in by_length.items()]


def at(day: date, clock: str, tz: str) -> int:
    hour, minute = divmod(minutes_of(clock), 60)
    return to_utc(datetime(day.year, day.month, day.day, hour, minute), tz)
