"""23 Dec, the audit: what a day's limits count. The daily limit is "the most focused work Friday will plan in a day":
meals were counted in it, so once you'd worked your limit tonight's dinner left the plan, and the hours of today's room
the allocator gave long work didn't know of the ones already worked. "At most 4 hours of work a day" forgot the hours
already worked today. One count in the walls' check, the kernel, the start plan and CP-SAT alike."""

import numpy as np
import pytest
from ortools.sat.python import cp_model

from friday.core.pace import DayScales
from friday.engine.allocator import AllocatorInput, allocate
from friday.engine.checker import check
from friday.engine.compile import compile_problem
from friday.engine.construct import construct
from friday.engine.cpsat_deadlines import DeadlineModel
from friday.engine.evaluate import evaluate
from friday.engine.kernel import init_state, new_state
from friday.engine.problem import EngineItem, Problem
from tests.engine.helpers import at, item, plan, problem
from tests.engine.kernel_check import assert_kernel_matches, random_moves
from tests.engine.plans import random_plan
from tests.engine.test_allocator import NOW, make_days, work
from tests.engine.test_cpsat_deadlines import fixed_to


def dinner(day: int = 0, n: int = 5):  # noqa: ANN201
    return item("routine", n + day, title="Dinner", min_units=2, ideal_units=3, max_units=4,
                release_utc=at(day, "17:30"), due_utc=at(day, "20:30"))  # fmt: skip


def with_dinner(**kw: object) -> Problem:
    """A 4-hour limit, 8 hours of work due tomorrow night, and dinner tonight."""
    essay = item("assignment", 1, duration_units=32, due_utc=at(1, "23:00"), firmness="hard")
    return problem([essay, dinner()], ["late_work"], slots=None, days=2, cap_hours=4, **kw)


# Meals


def test_a_meal_takes_none_of_the_days_limit() -> None:
    p = with_dinner()
    assert [p.items[k].capped for k in ("item:1", "item:5")] == [True, False]
    essay = tuple(p.items["item:1"].allowed[:16])  # 4 hours today
    meal = p.items["item:5"].allowed[:3]
    assert check(p, {"item:1": essay, "item:5": meal}) == []
    one_more = tuple(p.items["item:1"].allowed[:17])
    assert [v.code for v in check(p, {"item:1": one_more, "item:5": meal})] == ["day_cap"]


def test_the_start_plan_places_the_meal_beside_a_full_day_of_work() -> None:
    c = compile_problem(with_dinner())
    made = c.plan_from_owner(construct(c))
    assert len(made["item:1"]) == 32 and len(made["item:5"]) >= 2
    assert check(c.problem, made) == []
    kept = c.plan_from_owner(construct(c, c.owner_from_plan(made), only=set()))
    assert kept == made  # and a plan kept from before keeps both


def test_cpsat_places_the_meal_beside_a_full_day_of_work() -> None:
    p = with_dinner()
    full = {"item:1": tuple(p.items["item:1"].allowed[:16]), "item:5": tuple(p.items["item:5"].allowed[:3])}
    assert fixed_to(DeadlineModel(p), full) in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    over = full | {"item:1": tuple(p.items["item:1"].allowed[:17])}
    assert fixed_to(DeadlineModel(p), over) == cp_model.INFEASIBLE


@pytest.mark.parametrize("seed", range(4))
def test_the_kernel_counts_the_limit_as_the_check_does(seed: int) -> None:
    p = problem([item("assignment", 1, duration_units=24, due_utc=at(1, "23:00")),
                 item("reading", 2, duration_units=12), dinner(0), dinner(1), dinner(2)],
                ["late_work", "late_night"], slots=None, days=3, fine_days=2, cap_hours=2)  # fmt: skip
    c = compile_problem(p)
    st = new_state(c.m)
    init_state(c.m, st, c.owner_from_plan(random_plan(p, np.random.default_rng(seed), 0.6)))
    assert_kernel_matches(c, st)
    random_moves(c, st, 1500, seed)


def test_dinner_stays_once_youve_worked_your_limit() -> None:
    p = with_dinner(progress_today_units={1: 16}, progress_units={1: 16})
    assert p.day_caps[0] == 0
    c = compile_problem(p)
    made = c.plan_from_owner(construct(c))
    assert len(made["item:5"]) >= 2 and check(p, made) == []


def test_a_meal_you_ate_today_takes_none_of_the_limit_either() -> None:
    assert with_dinner(progress_today_units={5: 3}).day_caps[0] == 16
    lunch = item("routine", 9, title="Lunch", min_units=2, ideal_units=3, max_units=3, status="done")
    eaten = with_dinner(progress_today_units={9: 3, 1: 4}, progress_units={1: 4}, finished=[lunch])
    assert eaten.day_caps[0] == 12  # the hour of work only


# The allocator's room for today, and meals in it


def test_a_meal_leaves_the_days_limit_to_work_in_the_forecast() -> None:
    days = make_days(3, free=40, cap=16)  # 32 free quarter hours a day, of which 16 may be work
    meals = [EngineItem(key=f"m{d}", amount="elastic", ideal=3, release_utc=at(d, "18:00"), capped=False)
             for d in range(3)]  # fmt: skip
    alloc = allocate(AllocatorInput(days, [*meals, work("a", 48, 2)], [], NOW, 3, at(3, "04:00")))
    assert alloc.capacity == [16, 16, 16] and sum(alloc.units["a"]) == pytest.approx(48)
    assert alloc.claimed() == [3, 3, 3]  # the load ahead counts the meals' blocks, so its room has theirs too
    tight = make_days(1, free=10, cap=16)  # 8 usable: a meal's time is time all the same
    assert allocate(AllocatorInput(tight, [meals[0], work("a", 9, 0)], [], NOW, 1, at(1, "04:00"))).capacity == [5]


# "At most N hours of work a day"

LOAD = [dict(type="daily_load", name="dl", weight=5, params=dict(threshold="4h"))]


def loaded(rule: dict | None = None, **kw: object) -> Problem:
    essay = item("assignment", 1, duration_units=40, due_utc=at(1, "22:00"))
    return problem([essay], [], [rule or LOAD[0]], slots=None, days=2, cap_hours=12, **kw)


def cost_today(p: Problem, units: int) -> int:
    return evaluate(p, plan(item_1=p.items["item:1"].allowed[:units])).rule_totals["dl"]


def test_a_days_hours_already_worked_count_toward_the_most_a_day() -> None:
    fresh, worked = loaded(), loaded(progress_today_units={1: 12}, progress_units={1: 12})
    assert cost_today(fresh, 16) == 0 and cost_today(worked, 4) == 0
    assert cost_today(worked, 8) == cost_today(fresh, 20) > 0  # an hour over the 4, either way
    past = loaded(progress_today_units={1: 20}, progress_units={1: 20})
    assert cost_today(past, 0) == 0 and cost_today(past, 4) == cost_today(fresh, 20)  # never below none


def test_tomorrow_is_as_it_was() -> None:
    p = loaded(progress_today_units={1: 12}, progress_units={1: 12})
    tomorrow = [s for s in p.items["item:1"].allowed if p.grid.slots[s].day == 1]
    assert evaluate(p, plan(item_1=tomorrow[:16])).rule_totals["dl"] == 0
    assert evaluate(p, plan(item_1=tomorrow[:17])).rule_totals["dl"] > 0


def test_only_the_work_the_rule_is_about_counts_and_what_you_finished_today_does() -> None:
    reading = dict(LOAD[0], scope={"preset": "Reading"})
    essay = item("reading", 1, title="Chapter 5", duration_units=40, due_utc=at(1, "22:00"))
    done = [item("reading", 7, title="Chapter 4", duration_units=8, status="done"),
            item("chore", 8, title="Laundry", duration_units=8, status="done")]  # fmt: skip
    p = problem([essay], [], [reading], slots=None, days=2, cap_hours=12, finished=done,
                progress_today_units={7: 8, 8: 8})  # fmt: skip
    assert cost_today(p, 8) == 0 and cost_today(p, 9) > 0  # 2 of its 4 hours read, the laundry isn't reading
    assert p.day_caps[0] == 48 - 16  # both took of the day's limit


@pytest.mark.parametrize("seed", range(3))
def test_the_kernel_prices_the_rest_of_today_as_the_evaluator_does(seed: int) -> None:
    p = problem([item("assignment", 1, duration_units=24, due_utc=at(1, "22:00")), item("reading", 2), dinner()],
                ["late_work"], LOAD, slots=None, days=3, fine_days=2, cap_hours=12,
                progress_today_units={1: 10, 2: 2}, progress_units={1: 10, 2: 2},
                scales=[DayScales(daily_load_threshold=0.5)] * 3)  # fmt: skip
    c = compile_problem(p)
    st = new_state(c.m)
    init_state(c.m, st, c.owner_from_plan(random_plan(p, np.random.default_rng(seed), 0.4)))
    random_moves(c, st, 1200, seed)


# A weekly goal's most


def goal(**fields: object):  # noqa: ANN201
    return item("goal", 1, target_units=16, release_utc=at(0, "04:00"), due_utc=at(7, "04:00"), min_chunk_units=1,
                **fields)  # fmt: skip


def cap_at(growth: float, **fields: object) -> int:
    scales = [DayScales(target_amount=growth)] * 14
    return problem([goal(**fields)], ["target_shortfall"], slots=None, days=14, scales=scales).items["item:1"].cap


def test_a_goal_may_be_given_all_a_push_asks_for() -> None:
    # On a Push the card said 8 h this week while the plan could hold 6 of them, one and a half times 4.
    assert cap_at(1.0) == 24 and cap_at(0.5) == 24  # an ordinary week's stays one and a half times
    assert cap_at(2.0) == 32 and cap_at(3.0) == 48
    assert cap_at(2.0, cap_units=20) == 20  # a most you set is yours


def test_only_the_days_of_the_goals_own_week_count() -> None:
    later = [DayScales()] * 7 + [DayScales(target_amount=3.0)] * 7
    assert problem([goal()], ["target_shortfall"], slots=None, days=14, scales=later).items["item:1"].cap == 24
    soon = [DayScales()] * 6 + [DayScales(target_amount=2.0)] * 8
    assert problem([goal()], ["target_shortfall"], slots=None, days=14, scales=soon).items["item:1"].cap == 32


def test_the_limit_is_todays_only_for_what_was_done_today() -> None:
    p = with_dinner(progress_today_units={1: 4}, progress_units={1: 4})
    assert p.day_caps == [12, 16]
