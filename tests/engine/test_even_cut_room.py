"""The even cut's share counts the room the allocator gives exam prep: each day's room less what meals and weekly goals
take first (allocator.room_for_fixed), as `allocate` places it (8 Dec, found with the cutoff; the user: "fix the stuff
that is not found"). Counted before those claims, the share was too big for the days: three finals cut to 49% with a
10-hour weekly goal, and the one past the plan still had 5h 30m of its cut prep that didn't fit before it.

Glass box: room_for_fixed, the share by hand. Black box: the cut share, allocated, fits, here and on random weeks."""

import random

import pytest

from friday.engine.allocator import allocate, day_capacities, room_for_fixed
from friday.engine.problem import EngineItem
from friday.planner.even_cut import cut_evenly, share_that_fits
from tests.engine.test_even_cut_share import DAY, alloc, prep, problem, work

ON = {"rules": [type("R", (), {"type": "even_cut", "enabled": True})()]}


def goal(key: str, units: int, days: int) -> EngineItem:
    """A weekly goal: `units` over the first `days` days."""
    return EngineItem(key=f"item:{key}", amount="target", target=units, release_utc=0, due_utc=days * DAY)


def meal(key: str, units: int, day: int) -> EngineItem:
    return EngineItem(key=f"item:{key}", amount="elastic", ideal=units, min=units, release_utc=day * DAY + 600)


# glass box


def test_room_for_fixed_is_the_room_less_what_goals_and_meals_claim_first() -> None:
    free = [20, 20, 20, 20]  # 95% of 20 units free: 19 a day
    assert room_for_fixed(alloc(free, [])) == day_capacities(alloc(free, [])) == [19, 19, 19, 19]
    assert room_for_fixed(alloc(free, [goal("piano", 8, 4)])) == [17, 17, 17, 17]  # 2 units a day
    assert room_for_fixed(alloc(free, [meal("lunch", 3, 1)])) == [19, 16, 19, 19]


def test_the_share_counts_the_room_left_after_a_weekly_goal() -> None:
    """100 units of prep due as day 4 begins: 76 units of room, 68 once the goal takes 2 a day."""
    exam = prep("final", 100, 4)
    assert share_that_fits(problem(exam), alloc([20] * 4, [exam])) == pytest.approx(0.76)
    assert share_that_fits(problem(exam), alloc([20] * 4, [exam, goal("piano", 8, 4)])) == pytest.approx(0.68)


def test_and_after_a_meal_on_its_day() -> None:
    exam = prep("final", 100, 4)
    assert share_that_fits(problem(exam), alloc([20] * 4, [exam, meal("lunch", 4, 2)])) == pytest.approx(0.72)


def test_nothing_claiming_leaves_the_share_as_it_was() -> None:
    exams = [prep("math", 30, 2), prep("chem", 30, 3), work("essay", 4, 3)]
    found = alloc([20] * 4, exams)
    assert room_for_fixed(found) == day_capacities(found)
    assert share_that_fits(problem(*exams), found) == pytest.approx((57 - 4) / 60)  # before chem: 3 days, the essay


# black box: the share fits where the allocator puts it


def cut_and_placed(items: list[EngineItem], free: list[int]) -> tuple[float, dict[str, int], dict[str, float]]:
    inp = alloc(free, items)
    cut = cut_evenly(ON, problem(*items), inp)  # type: ignore[arg-type]
    placed = allocate(inp)
    return (cut.share if cut else 1.0), placed.no_room, placed.over


def test_three_finals_and_a_weekly_goal_cut_to_what_fits_and_all_of_it_placed() -> None:
    items = [prep("math", 240, 5), prep("chem", 240, 6), prep("cs", 240, 9), goal("piano", 40, 7)]
    share, no_room, over = cut_and_placed(items, [32] * 10)
    assert share < 1 and no_room == {}
    assert all(over[f"item:{k}"] < 1 for k in ("math", "chem", "cs")), over


@pytest.mark.parametrize("seed", range(40))
def test_on_random_weeks_the_cut_prep_always_fits(seed: int) -> None:
    rng = random.Random(seed)
    n = rng.randint(6, 14)
    free = [rng.randint(0, 40) for _ in range(n)]
    items: list[EngineItem] = []
    for k in range(rng.randint(1, 4)):
        items.append(prep(f"exam{k}", rng.randint(8, 200), rng.randint(1, n) + rng.choice((0, 0.4))))
    for k in range(rng.randint(0, 2)):
        items.append(goal(f"goal{k}", rng.randint(4, 40), rng.randint(2, n)))
    for k in range(rng.randint(0, 3)):
        items.append(meal(f"meal{k}", rng.randint(2, 4), rng.randrange(n)))
    for k in range(rng.randint(0, 2)):
        items.append(work(f"hw{k}", rng.randint(2, 20), rng.randint(1, n)))
    share, no_room, over = cut_and_placed(items, free)
    # a sliver under a unit is rounding; the share never asks for more than fits (it said 5h 30m too much). With no room
    # at all (a share of 0) the rule keeps each prep's one unit, which has none: said as no room, not as cut to fit
    most = 1 + 1e-6 if share == 0 else 1
    assert all(over[i.key] < most for i in items if i.preset == "Exam prep"), (seed, share, over)
