"""The least lateness any plan could have (least.py, change 6): never over what the best plan has, or Friday would say
"nothing can finish earlier" of a plan that could; and close enough to it to be worth saying."""

import numpy as np
import pytest

from friday.engine.checker import check
from friday.engine.compile import compile_problem
from friday.engine.kernel import init_state, new_state
from friday.engine.least import least_lateness
from friday.engine.problem import Problem
from tests.bench.generator import tiny
from tests.engine import golden
from tests.engine.brute import every_assignment
from tests.engine.helpers import at, item, problem

LATE = ["late_work", "late_tasks"]


def lateness(c, plan) -> int:  # noqa: ANN001
    st = new_state(c.m)
    init_state(c.m, st, c.owner_from_plan(plan))
    return int(st.stage_value[0] - st.besides_late[0])


def really_least(p: Problem) -> int:
    c = compile_problem(p)
    return min(lateness(c, plan) for plan in every_assignment(p) if not check(p, plan))


def work(item_id: int, units: int, due: str, **fields: object):  # noqa: ANN201
    return item("assignment", item_id, duration_units=units, due_utc=at(0, due), min_chunk_units=1,
                **({"importance": 3} | fields))  # fmt: skip


# Glass box


def test_a_week_with_room_for_everything_has_none() -> None:
    assert least_lateness(compile_problem(problem([work(1, 4, "12:00"), work(2, 4, "12:00")], LATE, slots=8))) == 0


def test_nothing_due_is_never_late() -> None:
    assert least_lateness(compile_problem(problem([item("chore", 1, duration_units=2)], LATE, slots=8))) == 0


@pytest.mark.parametrize("rules", [["late_work"], LATE], ids=["hours", "hours and tasks"])
@pytest.mark.parametrize(
    "items",
    [
        [work(1, 3, "10:30"), work(2, 3, "11:00")],
        [work(1, 2, "10:30", importance=1), work(2, 2, "10:30", importance=5), work(3, 2, "11:00")],
        [work(1, 5, "11:00"), work(2, 5, "11:30")],  # more than the time there is: some of it is left out
        [work(1, 4, "10:15"), work(2, 1, "10:15", importance=5)],
    ],
    ids=["a little over", "what matters goes first", "left out", "one that can wait"],
)
def test_it_is_a_floor_under_the_best_plan_and_with_pieces_of_any_length_the_very_least(items, rules) -> None:  # noqa: ANN001
    p = problem(items, rules, slots=6)
    least, best = least_lateness(compile_problem(p)), really_least(p)
    assert 0 < least <= best
    if rules == ["late_work"]:
        assert best - least <= len(items)  # thousandths rounded down
    else:
        assert least > least_lateness(compile_problem(problem(items, ["late_work"], slots=6)))


def test_a_days_most_counts() -> None:
    items = [work(1, 4, "11:00"), work(2, 4, "12:00")]
    roomy, full = (compile_problem(problem(items, ["late_work"], slots=8, cap_hours=h)) for h in (12, 1.5))
    assert least_lateness(roomy) == 0 < least_lateness(full)
    p = problem(items, ["late_work"], slots=8, cap_hours=1.5)
    assert abs(really_least(p) - least_lateness(full)) <= 2


# Black box


@pytest.mark.parametrize("seed", range(30))
def test_never_over_the_best_of_every_plan_there_is(seed: int) -> None:
    p = tiny(seed, n_slots=7, n_items=3 if seed % 2 else 2).build()
    assert least_lateness(compile_problem(p)) <= really_least(p)


@pytest.mark.parametrize("name", golden.fixture_names())
def test_never_over_the_research_s_plans(name: str) -> None:
    fixture = golden.read(name)
    p = golden.problem(fixture)
    c = compile_problem(p)
    least = least_lateness(c)
    assert all(least <= lateness(c, golden.plan_of(raw, p)) for raw in fixture["plans"])
    assert np.isfinite(least) and least >= 0
