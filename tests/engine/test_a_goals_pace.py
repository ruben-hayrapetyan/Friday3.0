"""24 Dec, the audit: how much a goal's paces ask of its week is one amount all week. It was averaged over the days
left, while all that was done counted against it: Guitar, 10 hours a week with a Push on Sunday only, asked for 11.4
hours on Monday and 20 on Sunday; with an Easy weekend, 7.1 on Monday and none on Saturday; Easy until Friday, 2.9 and
then, on Saturday, all 10. What the plan prices, what the forecast sets aside and the most it may have go by the same
days."""

import pytest

from friday.core.pace import DayScales
from friday.core.time import format_utc
from friday.engine.allocator import AllocatorInput, goal_by_day
from friday.engine.evaluate import evaluate
from friday.engine.problem import Problem
from friday.engine.rules.measures import pace_of
from tests.engine.helpers import at, item, plan, problem
from tests.engine.test_allocator import make_days

EASY, USUAL, PUSH = (DayScales(target_amount=g, target_weight=g) for g in (0.0, 1.0, 2.0))
WEEKS = {
    "a Push on Sunday": ([USUAL] * 6 + [PUSH], 8 / 7),
    "an Easy weekend": ([USUAL] * 5 + [EASY] * 2, 5 / 7),
    "Easy until Friday": ([EASY] * 5 + [USUAL] * 2, 2 / 7),
}


def week(paces: list[DayScales], day: int, units: int = 42, **fields: object) -> Problem:
    """Guitar's week from Monday, planned from `day` at 10am, the paces of its days as given."""
    return problem([item("goal", 1, target_units=units, release_utc=at(0, "04:00"), due_utc=at(7, "04:00"),
                         min_chunk_units=1, neglect_carry=0, **fields)],
                   ["target_shortfall"], now=at(day, "10:00"), slots=None, days=14,
                   scales=[*paces[day:], *[USUAL] * 14], scales_gone=paces[:day])  # fmt: skip


@pytest.mark.parametrize("day", range(7))
@pytest.mark.parametrize("paces, share", WEEKS.values(), ids=WEEKS)
def test_a_week_asks_for_the_same_amount_every_day_of_it(paces: list[DayScales], share: float, day: int) -> None:
    p = week(paces, day)
    goal = p.items["item:1"]
    assert pace_of(goal, goal.due_utc or 0) == pytest.approx(share)
    asked = round(42 * share)
    goal.progress = asked - 8  # two hours short of it: they're worth planning, and no more
    free = [s for s in goal.allowed if p.grid.units[s] == 1]
    cost = [evaluate(p, plan(item_1=free[:n])).stage_values["preferences"] for n in (0, 4, 8, 12)]
    assert cost[0] > cost[1] > cost[2] == 0
    assert 0 < cost[3] < cost[1]  # an hour more than it asks for costs a hair, so it isn't kept (`beyond`)


@pytest.mark.parametrize("day", range(7))
@pytest.mark.parametrize("paces, share", WEEKS.values(), ids=WEEKS)
def test_the_forecast_sets_aside_whats_left_of_that_amount(paces: list[DayScales], share: float, day: int) -> None:
    p = week(paces, day)
    goal = p.items["item:1"]
    goal.progress = 4
    days = make_days(7 - day, scales=paces[day:])
    inp = AllocatorInput(days, [goal], [], at(day, "10:00"), 14, at(14 + day, "04:00"))
    asked = goal_by_day(inp, goal, 0, 7 - day)
    assert sum(asked.values()) == pytest.approx(42 * share - 4)
    if day == 4 and paces[5] is EASY:
        assert asked[0] == pytest.approx(42 * share - 4)  # none of it on the Easy days


def test_the_most_it_may_have_stays_when_a_pushs_days_are_over() -> None:
    paces = [PUSH] * 2 + [USUAL] * 5
    assert {week(paces, day, units=16).items["item:1"].cap for day in range(7)} == {32}  # it fell to 24 on Wednesday


def test_a_goal_made_partway_through_goes_by_the_days_from_then() -> None:
    p = week([PUSH] * 3 + [USUAL] * 4, 5, created_utc=format_utc(at(3, "16:00")))
    goal = p.items["item:1"]
    assert pace_of(goal, goal.due_utc or 0) == pytest.approx(1.0)  # the Push was over before it was made
    during = week([USUAL] * 3 + [PUSH] * 2 + [USUAL] * 2, 5, created_utc=format_utc(at(3, "16:00")))
    assert pace_of(during.items["item:1"], at(7, "04:00")) == pytest.approx(6 / 4)


def test_a_week_past_the_plans_end_goes_by_the_days_inside_it() -> None:
    p = problem([item("goal", 1, target_units=42, release_utc=at(0, "04:00"), due_utc=at(7, "04:00"))],
                ["target_shortfall"], now=at(0, "10:00"), slots=None, days=2,
                scales=[USUAL, PUSH, *[EASY] * 5])  # fmt: skip
    assert pace_of(p.items["item:1"], p.grid.horizon_end) == pytest.approx(1.5)
