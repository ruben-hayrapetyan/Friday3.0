"""23 Dec, the audit: a weekly goal asks for its week, all week. Guitar, 10 hours a week, 5 done by Thursday: the goal
was scaled by the days left while all that was done still counted against it, so on Thursday it asked for 5.4 hours and
got 30 minutes, with Thursday to Sunday free. How much a goal asks for goes by where its time began (the week's start,
or when you made it), never by now."""

import pytest

from friday.engine.evaluate import evaluate
from friday.engine.problem import EngineItem, Problem
from friday.engine.rules.measures import window_share_and_growth
from tests.engine.helpers import at, item, plan, problem

WEEK = (at(0, "04:00"), at(7, "04:00"))


def goal(p: Problem) -> EngineItem:
    return p.items["item:1"]


def week(day: int, days: int = 14, began: int | None = None, units: int = 40, **fields: object) -> Problem:
    """A goal of the week from Monday, planned from `day` at 10am."""
    p = problem([item("goal", 1, target_units=units, release_utc=fields.pop("release", WEEK[0]),
                      due_utc=fields.pop("due", WEEK[1]), min_chunk_units=1, neglect_carry=0)],
                ["target_shortfall"], now=at(day, "10:00"), slots=None, days=days, **fields)  # fmt: skip
    goal(p).began_utc = began
    return p


@pytest.mark.parametrize("day", range(7))
def test_a_goal_asks_for_its_whole_week_whatever_the_day(day: int) -> None:
    assert window_share_and_growth(week(day), goal(week(day)))[0] == 1.0


def test_the_hours_missed_are_worth_planning_later_in_the_week() -> None:
    p = week(3)
    goal(p).progress = 20  # 5 of its 10 hours done by Thursday
    free = [s for s in goal(p).allowed if p.grid.units[s] == 1]
    costs = [evaluate(p, plan(item_1=free[:n])).stage_values["preferences"] for n in range(0, 24, 4)]
    assert costs == sorted(costs, reverse=True) and len(set(costs)) == 6  # each hour up to the 10th is worth its time
    assert costs[5] == 0


def test_a_goal_made_partway_through_its_week_asks_for_the_rest_of_it() -> None:
    # "The rest of this week counts pro rata" (commands/ongoing.py): with half the week left, half of it.
    p = week(3, began=at(3, "16:00"))
    assert window_share_and_growth(p, goal(p))[0] == pytest.approx(0.5)
    later = week(5, began=at(3, "16:00"))
    assert window_share_and_growth(later, goal(later))[0] == pytest.approx(0.5)  # and it stays so
    ahead = week(0, began=at(-20, "10:00"))
    assert window_share_and_growth(ahead, goal(ahead))[0] == 1.0  # made weeks before: all of it


def test_a_week_that_runs_past_the_plan_asks_for_the_part_inside_it() -> None:
    p = week(3, days=2, release=WEEK[0], due=at(8, "04:00"))  # planned Thursday 10am to Saturday 4am: 5 of its 8 days
    assert window_share_and_growth(p, goal(p))[0] == pytest.approx(5 / 8)


def test_a_goal_with_no_start_of_its_own_begins_when_you_made_it() -> None:
    p = week(3, release=None, began=at(1, "04:00"))
    assert window_share_and_growth(p, goal(p))[0] == 1.0
    unknown = week(3, release=None)
    assert window_share_and_growth(unknown, goal(unknown))[0] == 1.0  # not known: from now
