"""The search goes on in rounds while a round betters the plan (change 6, 24 Dec). A fixed number of tries was too few
for a student's first week (460 to-dos: 9% worse than the planner before) and more than a packed week had any use for.
Counted in tries, never by the clock, so a plan is the same on every computer."""

from dataclasses import replace

import numpy as np
import pytest

from friday.core.settings import DEFAULTS
from friday.engine import scheduler
from friday.engine.scheduler import SchedulerConfig, schedule
from friday.planner.build import scheduler_config
from tests.bench.yardstick import weeks
from tests.engine.configs import fast

NAMES = ["chains-101", "sittings-104", "broken-103", "tight-101"]


def week(name: str):  # type: ignore[no-untyped-def]
    return dict(weeks([int(name.split("-")[1])]))[name]()


def in_rounds(most: int, steps: int = 8_000) -> SchedulerConfig:
    return replace(fast(steps=steps, chains=2, threads=2, fallback=False), rounds=most)


@pytest.fixture
def searches(monkeypatch: pytest.MonkeyPatch) -> list[list]:
    """What each round of the search handed back, best first."""
    found: list[list] = []
    real = scheduler.anneal

    def counted(*given: object, **named: object) -> list:
        found.append(real(*given, **named))
        return found[-1]

    monkeypatch.setattr(scheduler, "anneal", counted)
    monkeypatch.setattr(scheduler, "sittings_placed", lambda c, owner, *rest: owner)  # it searches too, on its own
    return found


@pytest.mark.parametrize("name", NAMES)
def test_it_goes_on_while_a_round_betters_the_plan_and_no_longer(name: str, searches: list[list]) -> None:
    schedule(week(name), in_rounds(6))
    best = [found[0].stage_values for found in searches]
    least = min(values[0] for values in best)
    assert 2 <= len(best) <= 6
    assert all(later[1:] < sooner[1:] or later < sooner for sooner, later in zip(best[:-2], best[1:-1], strict=True)), (
        best
    )
    assert all(values[0] <= least * 1.0011 for values in best[:-1]), best  # its 0.1% isn't added up round by round


@pytest.mark.parametrize("name", NAMES)
def test_more_rounds_never_end_in_a_worse_plan(name: str) -> None:
    values = [tuple(schedule(week(name), in_rounds(most)).stage_values.values()) for most in (1, 3, 8)]
    assert values[0][0] * 1.001 >= values[1][0] and values[1][0] * 1.001 >= values[2][0]
    if values[0][0] == values[1][0] == values[2][0]:
        assert values[0] >= values[1] >= values[2]


def test_a_round_starts_from_the_best_plans_of_the_one_before_with_moves_of_its_own(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    began: list[tuple[int, list[bytes]]] = []
    ended: list[list[bytes]] = []
    real = scheduler.anneal

    def seen(c, owners, protected, config, *rest, **named):  # type: ignore[no-untyped-def]
        began.append((config.seed, [o.tobytes() for o in owners]))
        out = real(c, owners, protected, config, *rest, **named)
        ended.append([o.owner.tobytes() for o in out])
        return out

    monkeypatch.setattr(scheduler, "anneal", seen)
    monkeypatch.setattr(scheduler, "sittings_placed", lambda c, owner, *rest: owner)
    schedule(week("chains-101"), in_rounds(6))
    assert len({seed for seed, _ in began}) == len(began) > 1
    for (_, starts), before in zip(began[1:], ended, strict=False):
        assert starts[0] == before[0] and len(set(starts)) == len(starts) and set(starts) <= set(before)


def test_a_plan_nothing_could_better_isnt_searched_again(searches: list[list]) -> None:
    problem = week("tight-101")
    for item in list(problem.items)[1:]:
        del problem.items[item]
    plan = schedule(problem, in_rounds(6))
    if not any(plan.stage_values.values()):
        assert len(searches) == 1


def test_stopped_it_starts_no_other_round(searches: list[list]) -> None:
    stop = np.ones(1, dtype=np.int64)
    assert schedule(week("chains-101"), in_rounds(6), cancel=stop).cancelled
    assert len(searches) == 1


def test_it_ships_with_rounds() -> None:
    assert scheduler_config(DEFAULTS).rounds == 8
