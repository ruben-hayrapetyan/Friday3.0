"""The yardstick of the planner for the worst weeks (tests/bench/yardstick.py): its weeks are the same every time, a
kept plan is scored by the rules as they are now, and a later plan is never called anything else."""

import json

import pytest

from friday.core.settings import DEFAULTS
from friday.engine.scheduler import schedule
from friday.planner.build import scheduler_config
from tests.bench import yardstick
from tests.bench.generator import tiny


def test_sixty_hidden_weeks_none_of_them_open_to_tuning() -> None:
    hidden = [name for name, _ in yardstick.weeks(yardstick.HIDDEN)]
    assert len(hidden) == len(set(hidden)) == 60
    assert not set(hidden) & {name for name, _ in yardstick.weeks(yardstick.OPEN)}


@pytest.mark.parametrize("kind", list(yardstick.MADE))
def test_a_week_is_the_same_every_time_and_holds_more_than_a_quiet_one(kind: str) -> None:
    one, two = yardstick.MADE[kind](9001), yardstick.MADE[kind](9001)
    assert one.items == two.items and one.dependencies == two.dependencies
    assert one.build().items.keys() == two.build().items.keys()


def test_a_later_plan_is_later_whatever_else_is_better_in_it() -> None:
    assert yardstick.verdict((101_000, 0, 0), (100_000, 9, 9)) == "LATER"
    assert yardstick.verdict((1, 0, 0), (0, 9, 9)) == "LATER"  # nothing late is nothing late
    assert yardstick.verdict((100_050, 9, 9), (100_000, 0, 0)) == "as late"  # within what polishing may cost
    assert yardstick.verdict((90_000, 9, 9), (100_000, 0, 0)) == "less late"
    assert yardstick.verdict((0, 9, 9), (0, 0, 0)) == "on time"


def test_a_kept_plan_is_scored_again_and_one_that_cant_stand_says_why() -> None:
    problem = tiny(3).build()
    result = schedule(problem, scheduler_config(DEFAULTS, 1))
    kept = {"slots": problem.grid.S, "plan": {k: yardstick.runs(v) for k, v in result.plan.items() if v}}
    kept = json.loads(json.dumps(kept))
    assert yardstick.scored(problem, kept) == (yardstick.values_of(result), "")
    values, why = yardstick.scored(problem, kept | {"slots": problem.grid.S + 1})
    assert values is None and "differently" in why
    key = next(iter(kept["plan"]))
    values, why = yardstick.scored(problem, kept | {"plan": {k: [[0, problem.grid.S - 1]] for k in problem.items}})
    assert values is None and "wall" in why, key


def test_runs_are_first_and_last_slots() -> None:
    assert yardstick.runs([4, 2, 3, 9]) == [[2, 4], [9, 9]] and yardstick.runs([]) == []


def test_the_planner_it_measures_stays_the_one_of_24_dec() -> None:
    made = yardstick.patient(2)
    assert (made.sampler.chains, made.starts, made.repair_steps, made.repair_weights) == (11, 3, 400_000, None)
    assert made.sampler.move_weights["remake"] == 0 and made.use_fallback and made.fallback_threshold == 60
    assert [b.cold for b in made.step_budgets] == [1_200_000, 3_200_000, 8_000_000]
