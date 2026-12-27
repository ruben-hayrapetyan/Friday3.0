"""The planner as it ships (change 6, 24 Dec): "an overloaded week is planned in under a second instead of about 17,
gives the same answer on every machine, and is a better plan". Its numbers were chosen on the 30 open weeks
(tests/bench/race.py): beside the planner before it, 11% less late, wellbeing within 2%, in 5.6 seconds of one core
where that took 37."""

import pytest

from friday.core.settings import DEFAULTS
from friday.engine import scheduler
from friday.engine.scheduler import schedule
from friday.planner.build import scheduler_config
from tests.bench.race import dragged
from tests.bench.yardstick import weeks

# how late each week's plan was with the planner before (the deadlines stage's value, race of 24 Dec)
BEFORE = {
    "overload-102": 169_009_055,
    "overload-103": 205_014_554,
    "chains-103": 935_093,
    "broken-104": 11_697_845,
    "tight-102": 1_578_624,
    "person-100": 180_599,
}


def test_what_it_searches_with() -> None:
    made = scheduler_config(DEFAULTS)
    assert (made.sampler.chains, made.starts, made.rounds, made.repair_steps) == (8, 4, 8, 50_000)
    assert [scheduler.step_budget(made, n, warm) for n in (5, 500) for warm in (False, True)] == [100_000] * 4
    big = made.sampler.move_weights["remake"], made.mending["remake"], made.settling["remake"]
    assert big == (0.3, 1.0, 0.05)
    assert {k: v for k, v in made.mending.items() if k != "remake"} == {
        k: v for k, v in made.sampler.move_weights.items() if k != "remake"
    }


def test_the_big_move_taken_out_in_your_settings_is_out_everywhere() -> None:
    engine = DEFAULTS["engine"].model_copy(
        update={"move_weights": dict(DEFAULTS["engine"].move_weights) | {"remake": 0.0}}
    )
    made = scheduler_config(DEFAULTS | {"engine": engine})
    assert made.sampler.move_weights["remake"] == made.mending["remake"] == made.settling["remake"] == 0


@pytest.mark.parametrize("name", list(BEFORE))
def test_a_packed_week_is_no_later_than_before_and_no_solver_is_asked(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    def asked(*given: object) -> None:
        raise AssertionError("the exact solver was asked")

    monkeypatch.setattr(scheduler, "deadline_portfolio", asked)
    week = dict(weeks([int(name.split("-")[1])]))[name]()
    plan = schedule(week, scheduler_config(DEFAULTS))
    assert plan.stage_values["deadlines"] <= BEFORE[name] * 1.001
    assert plan.fallback == "none"


@pytest.mark.parametrize("name", ["broken-104", "broken-102", "chains-103"])
def test_a_replan_is_no_later_than_planning_afresh(name: str) -> None:
    """One block dragged a day later, on a plan the planner before this one had made: the replan began only from that
    plan, and stayed as late as it was (broken-104, 24 Dec: 12.1 million where a plan made afresh had 11.4)."""
    again = dragged(name)
    config = scheduler_config(DEFAULTS)
    replan, afresh = schedule(again(), config, warm=True), schedule(again(), config)
    assert replan.stage_values["deadlines"] <= afresh.stage_values["deadlines"] * 1.002
