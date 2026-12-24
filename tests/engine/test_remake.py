"""The big move (remake.py, change 6): clear a stretch of the week and put it back together. Work that fits only once
several others have all made way was left out or late, however long the small moves searched."""

import time

import numpy as np
import pytest

from friday.core.settings import DEFAULT_MOVE_WEIGHTS, DEFAULTS, validate_value
from friday.engine import least, scheduler
from friday.engine.chain import TO_THE_END, run_chain
from friday.engine.checker import check
from friday.engine.compile import Compiled, compile_problem
from friday.engine.construct import construct
from friday.engine.kernel import (
    MOVE_NAMES,
    N_MOVES,
    REMAKE,
    init_state,
    move_cumulative,
    new_state,
    protected_items,
    seed_rng,
    undo,
)
from friday.engine.least import least_lateness
from friday.engine.moves import touched_items
from friday.engine.problem import Problem
from friday.engine.remake import OUT, propose
from friday.engine.repair import deadline_value, repair
from friday.engine.sampler import anneal
from friday.engine.scheduler import valid
from friday.planner.build import Dependency, Pin
from tests.engine.configs import fast
from tests.engine.helpers import at, item, problem

LATE = ["late_work", "late_tasks"]


def grading_week():  # noqa: ANN201
    """10:00–18:00 with a meeting at 1:45: two gaps, 15 slots before it and 16 after. Grading takes three hours in one
    sitting, and four things of an hour each, all due at 6 PM, stand spread over both gaps: grading fits in either
    only once the others have closed up in the rest."""
    meeting = item("commitment", 9, start_utc=at(0, "13:45"), end_utc=at(0, "14:00"))
    whole = dict(due_utc=at(0, "18:00"), importance=3, shape="one_sitting", max_chunk_units=None)
    grading = item("assignment", 1, duration_units=12, **whole)
    errands = [item("assignment", k, duration_units=4, **whole) for k in (2, 3, 4, 5)]
    c = compile_problem(problem([meeting, grading, *errands], LATE, slots=32))
    owner = np.full(c.m.S, -1, dtype=np.int16)
    for key, first in (("item:2", 1), ("item:3", 8), ("item:4", 18), ("item:5", 26)):
        owner[first : first + 4] = c.keys.index(key)
    return c, owner


def weights(**given: float) -> dict[str, float]:
    return DEFAULT_MOVE_WEIGHTS | given


def held(c, owner: np.ndarray, key: str) -> int:  # noqa: ANN001
    return int(sum(c.m.units[s] for s in range(c.m.S) if owner[s] == c.keys.index(key)))


# Glass box


def test_the_week_starts_valid_with_the_grading_left_out() -> None:
    c, owner = grading_week()
    assert valid(c, owner) and held(c, owner, "item:1") == 0 and deadline_value(c, owner) > 0
    assert all(item.shape == "one_sitting" for item in c.problem.items.values())


@pytest.mark.parametrize("seed", range(8))
def test_a_few_big_moves_place_what_needs_others_to_make_way(seed: int) -> None:
    c, owner = grading_week()
    found = repair(c, owner, 400, seed, dict.fromkeys(DEFAULT_MOVE_WEIGHTS, 0.0) | {"remake": 1.0})
    assert held(c, found, "item:1") == 12 and valid(c, found)
    assert all(held(c, found, f"item:{k}") == 4 for k in (2, 3, 4, 5))


@pytest.mark.parametrize("seed", range(4))
def test_the_search_as_it_ships_uses_them(seed: int) -> None:
    c, owner = grading_week()
    config = fast(steps=20_000, seed=seed).sampler
    found = anneal(c, owner, protected_items(c.m, owner), config, 20_000, True, 0.01)[0]
    assert found.stage_values[0] == 0 and found.stats[REMAKE, 1] > 0


@pytest.mark.parametrize("seed", range(4))
def test_a_late_step_moves_with_what_it_waits_for_and_what_waits_for_it(seed: int) -> None:
    # five steps of an hour each in the afternoon, the last late; an errand due whenever holds the morning
    steps = [item("assignment", k, duration_units=4, due_utc=at(0, "16:00"), importance=3, min_chunk_units=4)
             for k in range(1, 6)]  # fmt: skip
    errand = item("errand", 6, duration_units=8, due_utc=at(0, "18:00"), importance=3)
    deps = [Dependency(k + 1, k, 1.0, 0) for k in range(1, 5)]
    c = compile_problem(problem([*steps, errand], LATE, deps=deps, slots=32))
    owner = np.full(c.m.S, -1, dtype=np.int16)
    owner[0:8] = c.keys.index("item:6")
    for k in range(1, 6):
        owner[4 + 4 * k : 8 + 4 * k] = c.keys.index(f"item:{k}")
    assert valid(c, owner)
    found = repair(c, owner, 400, seed, dict.fromkeys(DEFAULT_MOVE_WEIGHTS, 0.0) | {"remake": 1.0})
    assert deadline_value(c, owner) > 0 == deadline_value(c, found) and valid(c, found)


@pytest.mark.parametrize("name", ["overload-100", "chains-103", "broken-104", "sittings-102"])
def test_after_any_number_of_big_moves_taken_or_put_back_every_total_is_exact(name: str) -> None:
    # 24 Dec: one that isn't taken is put back in one go, by a copy of the plan and its totals
    from tests.bench.yardstick import weeks

    c = compile_problem(dict(weeks([int(name.split("-")[1])]))[name]())
    st, fresh = new_state(c.m), new_state(c.m)
    init_state(c.m, st, construct(c))
    only = {move: float(move == "remake") for move in MOVE_NAMES}
    stats = np.zeros((N_MOVES, 3), dtype=np.int64)
    run_chain(c.m, st, np.zeros(c.m.I, dtype=bool), np.array([1.0, 1e-3, 1e-6]), np.full(4, -1, dtype=np.int64),
              move_cumulative(only), touched_items(c.m), touched_items(c.m), 1500, 0.3, 0.003, 0, 1e9, 3,
              st.owner.copy(), stats, np.full(3, np.inf), np.zeros(1, dtype=np.int64), TO_THE_END)  # fmt: skip
    proposed, taken, _ = stats[REMAKE]
    assert 0 < taken < proposed  # some of both
    init_state(c.m, fresh, st.owner.copy())
    for total in ("placed", "measure_value", "group_count", "stage_value", "besides_late", "day_units",
                  "item_violations"):  # fmt: skip
        assert (getattr(st, total) == getattr(fresh, total)).all(), total


def test_locks_stay_where_they_are_and_what_is_on_time_is_put_back_on_time() -> None:
    essay = item("assignment", 1, duration_units=8, due_utc=at(0, "14:00"), importance=3)
    reading = item("assignment", 2, duration_units=6, due_utc=at(0, "13:00"), importance=3)
    chore = item("chore", 3, duration_units=4)
    pins = [Pin(1, at(0, "11:00"), at(0, "12:00"), "locked")]
    c = compile_problem(problem([essay, reading, chore], LATE, pins=pins, slots=24))
    owner = np.full(c.m.S, -1, dtype=np.int16)
    owner[4:8] = owner[12:16] = c.keys.index("item:1")
    owner[8:12] = owner[0:2] = c.keys.index("item:2")
    protected, st, touched = protected_items(c.m, owner), new_state(c.m), touched_items(c.m)
    assert protected.sum() == 2
    init_state(c.m, st, owner)
    seed_rng(3)
    changed = 0
    for _ in range(500):
        st.counters[0] = 0
        n = propose(c.m, st, protected, REMAKE, touched)
        changed += n > 0
        assert (st.owner[4:8] == c.keys.index("item:1")).all()
        assert not (st.owner[12:] == c.keys.index("item:2")).any()
        assert not st.scratch[OUT].any()  # nothing is still counted as taken out by the next move
        if n:
            undo(c.m, st)
        assert (st.owner == owner).all()
    assert changed > 400


def test_weights_saved_before_the_big_move_go_on_standing() -> None:
    old = {k: 2.0 for k in DEFAULT_MOVE_WEIGHTS if k != "remake"}
    engine = validate_value("engine", DEFAULTS["engine"].model_dump(mode="json") | {"move_weights": old})
    assert engine.move_weights == old | {"remake": DEFAULT_MOVE_WEIGHTS["remake"]}


def test_a_search_for_less_lateness_ends_at_the_least_there_could_be() -> None:
    c, owner = grading_week()
    assert c.least == least_lateness(c) == 0 < deadline_value(c, owner)
    repair(c, owner, 10, 1, DEFAULT_MOVE_WEIGHTS)  # compiled, before it's timed
    began = time.perf_counter()
    found = repair(c, owner, 200_000_000, 1, DEFAULT_MOVE_WEIGHTS)  # minutes of tries, were they all used
    assert deadline_value(c, found) == 0 and time.perf_counter() - began < 20


def too_much_by_noon() -> Problem:
    """Six hours due at noon, on a day that starts at 8: two of them late whatever the plan."""
    return problem([item("assignment", n, duration_units=8, due_utc=at(0, "12:00"), min_chunk_units=1, firmness="hard")
                    for n in (1, 2, 3)], LATE, now=at(0, "08:00"), slots=32)  # fmt: skip


def test_work_no_plan_could_have_on_time_is_not_searched_for(monkeypatch: pytest.MonkeyPatch) -> None:
    from friday.engine import repair as repairs

    c = compile_problem(too_much_by_noon())
    owner = construct(c)
    assert deadline_value(c, owner) == c.least > 0
    monkeypatch.setattr(repairs, "run_chain", lambda *a: pytest.fail("searched, with nothing to be found"))
    assert repair(c, owner, 1000, 1, DEFAULT_MOVE_WEIGHTS) is owner


@pytest.mark.parametrize("warm", [False, True])
def test_the_exact_solver_is_not_asked_when_nothing_could_be_less_late(warm: bool, monkeypatch) -> None:  # noqa: ANN001
    asked = []
    monkeypatch.setattr(scheduler, "deadline_fallback", lambda c, owner, *a: (asked.append(1), (owner, "none"))[1])
    result = scheduler.schedule(too_much_by_noon(), fast(), warm=warm)
    assert result.stage_values["deadlines"] == result.least > 0 and not asked and result.fallback == "none"


def test_the_exact_solver_is_still_asked_when_something_might_be(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = []
    monkeypatch.setattr(scheduler, "deadline_fallback", lambda c, owner, *a: (asked.append(1), (owner, "none"))[1])
    monkeypatch.setattr(Compiled, "least", 0)  # as if the floor were lower than any plan
    assert scheduler.schedule(too_much_by_noon(), fast()).stage_values["deadlines"] > 0 and asked


def test_a_week_with_nothing_late_never_works_out_the_least(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(least, "least_lateness", lambda c: pytest.fail("worked out for nothing"))
    easy = problem([item("assignment", 1, duration_units=2, due_utc=at(0, "17:00"))], LATE, slots=16)
    assert scheduler.schedule(easy, fast()).stage_values["deadlines"] == 0


# Black box


@pytest.mark.parametrize("seed", range(3))
def test_every_plan_it_leads_to_passes_the_checker(seed: int) -> None:
    c, owner = grading_week()
    config = fast(steps=20_000, seed=seed).sampler
    found = anneal(c, owner, protected_items(c.m, owner), config, 20_000, False, 0.01)[0]
    assert check(c.problem, c.plan_from_owner(found.owner)) == []
