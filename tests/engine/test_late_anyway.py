"""Work that's late whatever the plan makes nothing else late (25 Dec, the user's yes to: "work that can still be on
time stays on time when something else is hopelessly late anyway"). Seen first: a 30-hour paper added the evening before
it's due made a homework that fits before its own due 65 hours late, to end itself 77 hours late instead of 80."""

from typing import Any

import pytest

from friday.engine.compile import compile_problem
from friday.engine.evaluate import evaluate
from friday.engine.late_anyway import soonest_done
from friday.engine.least import least_lateness
from friday.engine.problem import Problem
from friday.planner.build import Dependency, Pin
from tests.engine.brute import brute_force
from tests.engine.configs import fast
from tests.engine.direct_eval import direct_rule_costs
from tests.engine.helpers import MON10, at, item, plan, problem
from tests.scenarios.common import FRI, MON, THU, TUE, WED, days, run, wall

LATE = ["late_work", "late_tasks"]
MONTH = 30 * 24 * 60


def work(item_id: int, units: int, due: int, **fields: Any) -> Any:  # noqa: ANN401
    return item(
        "assignment", item_id, duration_units=units, due_utc=due, **({"min_chunk_units": 1, "importance": 3} | fields)
    )


def on_time(p: Problem, placed: dict[str, tuple[int, ...]], key: str) -> bool:
    it = p.items[key]
    ends = [int(p.grid.end[s]) for s in placed[key]]
    return sum(int(p.grid.units[s]) for s in placed[key]) == it.need and max(ends) <= it.own_due


# Black box: the best plan there is


@pytest.mark.parametrize("ago", [60, 24 * 60, MONTH, 6 * MONTH], ids=["an hour", "a day", "a month", "half a year"])
@pytest.mark.parametrize("matters", [3, 5], ids=["as much", "more"])
def test_overdue_work_never_takes_the_time_the_homework_needs(ago: int, matters: float) -> None:
    """Two quarter hours left tonight, then a wait till tomorrow: the homework's, however overdue the other is and
    though it matters more."""
    overdue = work(1, 2, MON10 - ago, importance=matters)
    homework = work(2, 2, at(0, "10:30"), importance=3)
    p = problem([overdue, homework, wall(90, MON, "10:30", "23:45")], LATE, slots=None, days=2)
    result = run(p)
    assert on_time(p, result.plan, "item:2")
    assert len(result.plan["item:1"]) > 0  # and it isn't left off for it


def test_work_that_cant_be_on_time_gives_way_and_the_rest_of_its_time_is_the_soonest_left() -> None:
    p = problem([work(1, 5, at(0, "10:45")), work(2, 2, at(0, "11:00"))], LATE, slots=8)
    for best in brute_force(p).plans:
        assert on_time(p, best, "item:2")
        assert max(best["item:1"]) == 6  # nothing else to do: seven quarter hours, no gap


@pytest.mark.parametrize("due", ["10:00", "23:00"])
def test_a_long_paper_that_matters_more_leaves_tomorrows_homework_on_time(due: str) -> None:
    """The one seen: 30 hours due in the morning, and 2¾ hours of homework due the same day, made late for it before."""
    paper = work(1, 120, at(TUE, "09:00"), min_chunk_units=2, importance=5)
    homework = work(2, 11, at(TUE, due), min_chunk_units=2)
    p = problem([paper, homework], [*LATE, "late_night", "chunk_cost"], now=at(MON, "18:00"), **days(7))
    result = run(p, fast(steps=60_000))
    assert on_time(p, result.plan, "item:2") and not on_time(p, result.plan, "item:1")


def test_among_what_cant_be_on_time_the_order_is_as_before() -> None:
    """The one that's been late longest first, and what matters more first."""
    items = [work(1, 2, MON10 - 5 * 1440), work(2, 2, MON10 - 1440), work(3, 1, at(0, "12:00"))]
    p = problem(items, LATE, slots=8)
    assert all(max(best["item:1"]) < min(best["item:2"]) for best in brute_force(p).plans)
    items = [work(1, 2, MON10 - 1440, importance=2), work(2, 2, MON10 - 1440, importance=5), work(3, 1, at(0, "12:00"))]
    p = problem(items, LATE, slots=8)
    assert all(max(best["item:2"]) < min(best["item:1"]) for best in brute_force(p).plans)


def test_what_waits_for_it_is_as_late_as_it() -> None:
    """A paper's last read-through, behind 5 quarter hours of writing, can't be done by 11am either."""
    writing, reading_it = work(1, 5, at(0, "14:00")), work(2, 1, at(0, "11:00"))
    p = problem([writing, reading_it, work(3, 2, at(0, "10:30"))], LATE, deps=[Dependency(2, 1)], slots=10)
    for best in brute_force(p).plans:
        assert on_time(p, best, "item:3") and on_time(p, best, "item:1")


# Black box: what stays as it was


def test_with_nothing_else_that_could_be_on_time_lateness_costs_what_it_did() -> None:
    p = problem([work(1, 2, MON10 - 1440), work(2, 2, MON10 - 60)], LATE, slots=8)
    assert {i.late_share for i in p.items.values()} == {1.0}


def test_with_nothing_late_whatever_the_plan_nothing_changes() -> None:
    """Two that fit alone but not both: one of them is late, by the count and the hours as before."""
    p = problem([work(1, 4, at(0, "11:00")), work(2, 4, at(0, "11:00"))], LATE, slots=8)
    assert {i.late_share for i in p.items.values()} == {1.0}


def test_exam_prep_that_cant_all_fit_before_its_exam_still_counts_in_full() -> None:
    """It isn't late but short: what's left out is never done at all."""
    prep = work(1, 6, at(0, "11:00"), expires=True)
    p = problem([prep, work(2, 2, at(0, "11:00"))], LATE, slots=8)
    assert p.items["item:1"].window_is_hard and p.items["item:1"].late_share == 1.0


# Glass box


def test_it_counts_a_tenth_or_less_and_every_evaluator_agrees() -> None:
    p = problem([work(1, 2, MON10 - 1440), work(2, 2, at(0, "11:00"))], LATE, slots=8)
    overdue, homework = p.items["item:1"], p.items["item:2"]
    assert homework.late_share == 1.0 and 0 < overdue.late_share <= 0.1
    for placed in (
        plan(item_1=(0, 1), item_2=(2, 3)),
        plan(item_1=(4, 5), item_2=(6, 7)),
        plan(item_1=(), item_2=(0,)),
    ):
        assert evaluate(p, placed).rule_totals == direct_rule_costs(p, placed)
    best = min(evaluate(p, b).stage_values["deadlines"] for b in brute_force(p).plans)
    assert 0 < least_lateness(compile_problem(p)) <= best


def test_an_hour_later_costs_it_a_tenth_of_what_it_costs_the_rest_however_overdue() -> None:
    for ago in (0, 1440, MONTH, 12 * MONTH):
        p = problem([work(1, 1, MON10 - ago), work(2, 1, at(0, "10:15"))], LATE, slots=9)
        late, fresh = p.items["item:1"], p.items["item:2"]
        rows = {key: sum((r.price(it, 8) - r.price(it, 4)) * r.p_weight for r in weighed(p))
                for key, it in (("late", late), ("fresh", fresh))}  # fmt: skip
        assert 0 < rows["late"] <= 0.11 * rows["fresh"], ago


class Weighed:
    def __init__(self, rule: Any) -> None:  # noqa: ANN401
        self.price, self.p_weight = rule.price, rule.effective_weight


def weighed(p: Problem) -> list[Weighed]:
    return [Weighed(r) for r in p.rules if r.type in ("late_work", "late_tasks")]


@pytest.mark.parametrize(
    ("built", "expected"),
    [
        ({"items": [work(1, 3, FAR := at(6, "12:00"))]}, 45),
        ({"items": [work(1, 3, FAR), wall(90, MON, "10:15", "11:00")]}, 45 + 45),  # around what's in the way
        (
            {"items": [work(1, 3, FAR, min_chunk_units=3), wall(90, MON, "10:15", "11:00")]},
            60 + 45,
        ),  # no piece so short
        ({"items": [work(1, 3, FAR, shape="one_sitting"), wall(90, MON, "10:30", "11:00")]}, 60 + 45),
        ({"items": [work(1, 3, FAR)], "pins": [Pin(1, at(0, "11:30"), at(0, "11:45"), "locked")]}, 105),  # locked later
        ({"items": [work(1, 3, FAR), work(2, 2, FAR)], "pins": [Pin(2, MON10, at(0, "10:30"), "locked")]}, 30 + 45),
        ({"items": [work(1, 3, FAR), work(2, 4, FAR)], "deps": [Dependency(1, 2)]}, 60 + 45),  # what it waits for
        (
            {"items": [work(1, 3, FAR), work(2, 4, FAR)], "deps": [Dependency(1, 2, 0.5, 15)]},
            45 + 45,
        ),  # half, and a wait
    ],
    ids=["alone", "a class", "pieces", "a sitting", "a lock", "another's lock", "a wait", "half and a lag"],
)
def test_the_soonest_it_can_be_done(built: dict[str, Any], expected: int) -> None:
    assert soonest_done(problem(**built, slots=8))["item:1"] == MON10 + expected


def test_the_days_most_and_a_week_too_short_count_too() -> None:
    p = problem([work(1, 12, at(6, "12:00"))], now=at(MON, "09:00"), cap_hours=2, **days(3))
    assert soonest_done(p)["item:1"] > at(TUE, "04:00") and soonest_done(p)["item:1"] < at(WED, "04:00")
    p = problem([work(1, 60, at(6, "12:00"))], now=at(MON, "09:00"), cap_hours=2, **days(3))
    assert soonest_done(p)["item:1"] == p.grid.horizon_end + 48 * 60


def test_two_that_wait_for_each_other_are_still_read() -> None:
    p = problem([work(1, 2, at(FRI, "12:00")), work(2, 2, at(THU, "12:00"))], deps=[Dependency(1, 2), Dependency(2, 1)],
                slots=8)  # fmt: skip
    assert set(soonest_done(p)) == {"item:1", "item:2"}
