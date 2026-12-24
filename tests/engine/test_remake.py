"""The big move (remake.py, change 6): clear a stretch of the week and put it back together. Work that fits only once
several others have all made way was left out or late, however long the small moves searched."""

import time

import numpy as np
import pytest

from friday.core.settings import DEFAULT_MOVE_WEIGHTS, DEFAULTS, validate_value
from friday.engine.checker import check
from friday.engine.compile import compile_problem
from friday.engine.kernel import REMAKE, init_state, new_state, protected_items, seed_rng, undo
from friday.engine.least import least_lateness
from friday.engine.moves import touched_items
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
    least = least_lateness(c)
    assert least == 0 < deadline_value(c, owner)
    repair(c, owner, 10, 1, DEFAULT_MOVE_WEIGHTS)  # compiled, before it's timed
    began = time.perf_counter()
    found = repair(c, owner, 200_000_000, 1, DEFAULT_MOVE_WEIGHTS)  # minutes of tries, were they all used
    assert deadline_value(c, found) == least and time.perf_counter() - began < 20
    # a plan already at it is handed back as it is, even with work late that no plan could have on time
    assert repair(c, owner, 200_000_000, 1, DEFAULT_MOVE_WEIGHTS, least=deadline_value(c, owner)) is owner


# Black box


@pytest.mark.parametrize("seed", range(3))
def test_every_plan_it_leads_to_passes_the_checker(seed: int) -> None:
    c, owner = grading_week()
    config = fast(steps=20_000, seed=seed).sampler
    found = anneal(c, owner, protected_items(c.m, owner), config, 20_000, False, 0.01)[0]
    assert check(c.problem, c.plan_from_owner(found.owner)) == []
