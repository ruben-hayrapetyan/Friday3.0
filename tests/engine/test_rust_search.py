"""The Rust search gives exactly what the numba one does: the same random draws, moves, totals and plans, step by step
(change 1, 25 Dec: the same Friday in a browser and on a phone, whose plan may not differ by a minute)."""

import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest

from friday.core.settings import DEFAULT_MOVE_WEIGHTS
from friday.engine import chain, kernel, least
from friday.engine.chain import TO_THE_END
from friday.engine.compile import Compiled, compile_problem
from friday.engine.construct import prepare_start
from friday.engine.explain import per_rule, why_not
from friday.engine.kernel import N_MOVES, State, item_violations, move_cumulative, new_state, protected_items
from friday.engine.moves import add_dependents, touched_items
from friday.engine.native import IN_RUST
from friday.engine.problem import Problem
from friday.engine.remake import propose
from friday.engine.scheduler import schedule
from tests.engine import rust_search
from tests.engine.configs import fast
from tests.engine.golden import problem, read
from tests.engine.instances import VARIANTS, variant
from tests.engine.made_up import made_up_week
from tests.engine.plans import random_plan
from tests.engine.test_kernel import GOLDEN

MADE_UP = [f"made-up-{seed}" for seed in range(12)]
WEEKS = [*GOLDEN, *VARIANTS, *MADE_UP]
ROOT = Path(__file__).resolve().parents[2]
rust = rust_search.rust()
CUMULATIVE = move_cumulative(DEFAULT_MOVE_WEIGHTS)


def a_problem(name: str) -> Problem:
    if name in MADE_UP:
        return made_up_week(int(name.rsplit("-", 1)[1]))
    return variant(name) if name in VARIANTS else problem(read(name))


def week(name: str) -> Compiled:
    return compile_problem(a_problem(name))


def some_plan(c: Compiled, seed: int, fill: float) -> np.ndarray:
    """A plan at random, whatever walls it breaks."""
    return c.owner_from_plan(random_plan(c.problem, np.random.default_rng(seed), fill))


def ints(*sizes: int) -> list[np.ndarray]:
    return [np.zeros(n, dtype=np.int64) for n in sizes]


def same(a: list[np.ndarray], b: list[np.ndarray]) -> bool:
    return all(np.array_equal(x, y) for x, y in zip(a, b, strict=True))


def assert_same_state(a: State, b: State) -> None:
    """Every total there is; the log and the copy a big move keeps are only what the last move left."""
    for name in set(State._fields) - {"log_slot", "log_owner", "kept"}:
        assert np.array_equal(getattr(a, name), getattr(b, name)), name


def by_each(c: Compiled, owner: np.ndarray) -> tuple[State, State]:
    """The plan in `owner` as numba sets it up, and as Rust does."""
    theirs, mine = new_state(c.m), new_state(c.m)
    kernel.init_state(c.m, theirs, owner)
    rust.init_state(c.m, mine, owner)
    assert_same_state(mine, theirs)
    return theirs, mine


@kernel.kernel
def numba_draws(seed, bounds, whole, real):  # noqa: ANN001, ANN201
    np.random.seed(seed)
    for q in range(bounds.shape[0]):
        whole[q] = np.random.randint(0, bounds[q])
        real[q] = np.random.random()


@pytest.mark.parametrize("seed", [0, 1, 2, 7919, 2**31, 2**32 - 1, 2**32 + 5, 123456789012])
def test_the_same_seed_draws_the_same_numbers(seed: int) -> None:
    bounds = np.random.default_rng(seed).integers(1, [2, 3, 64, 65, 700, 2**20, 2**30, 2**40] * 400)
    theirs, mine = [(np.zeros(len(bounds), dtype=np.int64), np.zeros(len(bounds))) for _ in range(2)]
    numba_draws(seed, bounds, *theirs)
    rust.call("draws", seed, bounds, len(bounds), *mine)
    assert same(mine, theirs)


@pytest.mark.parametrize("name", WEEKS)
def test_a_plan_costs_the_same(name: str) -> None:
    c = week(name)
    for seed in range(4):
        owner = some_plan(c, seed, 0.15 + 0.2 * seed)
        by_each(c, owner)
        theirs, mine = [ints(c.m.R, c.m.M, c.m.G, c.m.I) for _ in range(2)]
        kernel.rule_totals(c.m, owner, *theirs)
        rust.rule_totals(c.m, owner, *mine)
        assert same(mine, theirs)


@kernel.kernel
def numba_moves(M, st, protected, seed, move, tries, touched, said):  # noqa: ANN001, ANN201
    """`tries` moves of one kind one after another, whatever walls they break; said[q]: how many items each touched."""
    np.random.seed(seed)
    for q in range(tries):
        st.counters[0] = 0
        n = propose(M, st, protected, move, touched)
        if n > 0:
            n = add_dependents(M, touched, n)
            for k in range(n):
                i = touched[k]
                v = item_violations(M, st, i)
                st.counters[1] += v - st.item_violations[i]
                st.item_violations[i] = v
        said[q] = n


@pytest.mark.parametrize("move", range(N_MOVES), ids=kernel.MOVE_NAMES)
def test_each_kind_of_move_does_the_same(move: int) -> None:
    tries, moved = 300 if move == kernel.REMAKE else 1500, 0
    starts = [(name, c, some_plan(c, move, 0.4)) for name in [*GOLDEN, *MADE_UP] for c in [week(name)]]
    starts += [(name, s.c, s.owner) for name in [*GOLDEN, *MADE_UP] for s in [prepare_start(a_problem(name))]]
    for name, c, owner in starts:
        protected = protected_items(c.m, owner)
        states, saids = by_each(c, owner), ints(tries, tries)
        numba_moves(c.m, states[0], protected, 31 * move + 7, move, tries, touched_items(c.m), saids[0])
        rust.call("propose_many", c.m, states[1], protected, 31 * move + 7, move, tries, touched_items(c.m), saids[1])
        first = np.flatnonzero(saids[0] != saids[1])
        assert not len(first), f"{name}, try {first[0]}: {saids[0][first[0]]} items by numba, {saids[1][first[0]]} here"
        assert_same_state(*states)
        moved += int((saids[0] > 0).sum())
    assert moved > 20, "a move that never came to anything compares nothing"


def one_search(run_chain: Callable, c: Compiled, st: State, owner: np.ndarray, mending: bool, seed: int) -> tuple:
    """As Friday runs it: improving a plan with every wall kept, or `mending` one, walls as costs (repair.py)."""
    protected = np.zeros(c.m.I, dtype=bool) if mending else protected_items(c.m, owner)
    weights = np.array([1.0, 1e-4, 0.0]) if mending else np.array([1e6, 1000.0, 1.0])
    t0, t1, walls, penalty = (0.3, 0.003, 0, 1e9) if mending else (90.0, 2.5, 1, 0.0)
    best, stats, info = owner.copy(), np.zeros((N_MOVES, 3), dtype=np.int64), np.full(3, np.inf)
    end = run_chain(c.m, st, protected, weights, np.full(4, -1, dtype=np.int64), CUMULATIVE, touched_items(c.m),
                    touched_items(c.m), 40_000, t0, t1, walls, penalty, seed, best, stats, info,
                    np.zeros(1, dtype=np.int64), TO_THE_END)  # fmt: skip
    assert (stats[:, 0] > 0).all() and stats[:, 1].sum() > 100, "a search that hardly moved compares nothing"
    return np.array([end]), best, stats, info


@pytest.mark.parametrize("mending", [False, True])
@pytest.mark.parametrize("name", WEEKS)
def test_a_search_ends_at_the_same_plan(name: str, mending: bool) -> None:
    c = week(name)
    if mending:
        owner = some_plan(c, 5, 0.35)
    else:
        start = prepare_start(a_problem(name))
        c, owner = start.c, start.owner
    theirs, mine = by_each(c, owner)
    assert same(one_search(rust.run_chain, c, mine, owner, mending, 77),
                one_search(chain.run_chain, c, theirs, owner, mending, 77))  # fmt: skip
    assert_same_state(mine, theirs)


@pytest.mark.parametrize("name", GOLDEN)
def test_the_temperature_and_the_finish_come_out_the_same(name: str) -> None:
    """The two other searches: random moves tried for how much they change, and the tabu finish of a long search."""
    start = prepare_start(problem(read(name)))
    c, owner = start.c, start.owner
    weights, cap = np.array([1e6, 1000.0, 1.0]), np.full(4, -1, dtype=np.int64)
    sampled, finished = [], []
    for by, st, fresh in zip((chain, rust), by_each(c, owner), by_each(c, owner), strict=True):
        protected, work = protected_items(c.m, owner), (touched_items(c.m), touched_items(c.m))
        out = np.zeros((800, 3), dtype=np.int64)
        n = by.sample_deltas(c.m, st, protected, weights, CUMULATIVE, *work, 800, 13, out)
        sampled.append([np.array([n]), out])
        best, info, rest = owner.copy(), np.full(3, np.inf), ints(c.m.I, 25, 25)
        by.tabu(c.m, fresh, protected, weights, cap, CUMULATIVE, *work, 300, 25, 8, 501, best, info, *rest)
        finished.append([best, info, *rest, *fresh[:-1]])
    assert int(sampled[0][0][0]) > 20 and same(*sampled)
    assert not np.array_equal(finished[0][0], owner) and same(*finished)


def test_the_made_up_weeks_have_everything_a_search_looks_at() -> None:
    """25 Dec: none had a to-do being timed, so a mix-up of the shortest pieces went unseen."""
    models = [compile_problem(made_up_week(seed)).m for seed in range(24)]
    assert {int(k) for m in models for k in m.amount_kind} == {0, 1, 2, 3}
    seen = {
        "timed now": lambda m: (m.held.any(1) & (m.held_least < m.min_chunk)).any(),
        "a longest piece": lambda m: (m.max_chunk >= 0).any(),
        "a goal's most a day": lambda m: ((m.amount_kind == 2) & (m.ceiling > 0)).any(),
        "some of it done today": lambda m: (m.ceiling != m.ceiling_day0).any(),
        "waits, some with time between": lambda m: len(m.dep_source) and (np.diff(m.dep_lag, axis=1) > 1).any(),
        "one sitting": lambda m: (m.one_sitting & (m.amount_kind == 0)).any(),
        "a meal": lambda m: (m.one_sitting & (m.amount_kind == 1) & ~m.capped).any(),
        "a lock": lambda m: m.locked.any(),
        "a cost once for any of a group": lambda m: m.G > 0,
        "a cost for a piece's start": lambda m: len(m.st_m) > 0,
        "deadlines that aren't lateness": lambda m: m.m_besides_late.any() or m.price[3].any(),
    }
    assert [what for what, has in seen.items() if not any(has(m) for m in models)] == []


@pytest.mark.parametrize("seed", range(24))
def test_friday_makes_the_same_plan_with_either(seed: int, monkeypatch: pytest.MonkeyPatch) -> None:
    """All of planning a made-up week, every search in it by Rust, then by numba."""
    p = made_up_week(seed)
    config = fast(steps=4000, seed=seed, fallback=False)
    theirs = schedule(p, config)
    swapped = rust_search.in_place_of_numba(monkeypatch)
    assert {"friday.engine.sampler.run_chain", "friday.engine.repair.run_chain", "friday.engine.least.cheapest"} <= set(
        swapped
    )
    mine = schedule(p, config)
    assert mine.plan == theirs.plan and mine.evaluation.rule_totals == theirs.evaluation.rule_totals


def test_it_is_numbas_that_the_rust_search_is_held_to() -> None:
    """With Friday planning by the Rust one already (FRIDAY_SEARCH_LIB) every test here would compare it with itself."""
    modules = (kernel, chain, least)
    held_to = [getattr(m, name) for name in IN_RUST for m in modules if hasattr(m, name)]
    assert len(held_to) >= len(IN_RUST) and all(hasattr(f, "py_func") for f in held_to)


WITHOUT_NUMBA = """
import sys
for gone in ("numba", "llvmlite", "ortools", "pandas"):
    sys.modules[gone] = None  # importing it fails, as in a browser
import subprocess, threading
from friday.core import together
together.THREADS = False
def cannot(*given, **named):
    raise OSError("not in a browser")
threading.Thread.start = subprocess.Popen.__init__ = cannot
from tests.engine.test_rust_search import what_friday_says
print(what_friday_says())
"""


def what_friday_says() -> list:
    """Plans of a few made-up weeks, what each rule makes of them, and what moving their first block would cost."""
    said = []
    for seed in range(6):
        p = made_up_week(seed)
        result = schedule(p, fast(steps=3000, seed=seed, chains=3, threads=3, fallback=False))
        c = compile_problem(p)
        said.append((result.stage_values, sorted(result.plan.items()), per_rule(c, result.owner)))
        for key, slots in result.plan.items():
            if slots and not p.items[key].locked:
                said.append(why_not(c, result.owner, slots[0]))
                break
    return said


def test_friday_plans_the_same_with_no_numba_at_all() -> None:
    """The whole of it, in a Python of its own where numba can't be loaded and no thread or other program started, as in
    a browser: the big searches by Rust, the small helpers beside them in plain Python."""
    built = str(rust_search.library())  # named both ways: it can't build one, and this file asks for one as it's read
    env = os.environ | {"FRIDAY_SEARCH_LIB": built, "FRIDAY_SEARCH_BUILT": built}
    said = subprocess.run([sys.executable, "-W", "error::RuntimeWarning", "-c", WITHOUT_NUMBA], capture_output=True,
                          text=True, cwd=ROOT, env=env, check=False)  # fmt: skip
    assert said.returncode == 0, said.stderr[-2000:]
    assert said.stdout.strip() == str(what_friday_says())


def test_the_least_lateness_there_could_be_is_the_same(monkeypatch: pytest.MonkeyPatch) -> None:
    """Given out quarter hour by quarter hour (least.py), in weeks with days full to their most and work late anyway."""
    by_numba, late, full = least.cheapest, 0, 0

    def by_both(*given: np.ndarray) -> int:
        nonlocal late, full
        copies = [a.copy() for a in given]
        cost = by_numba(*given)
        assert rust.cheapest(*copies) == cost
        assert same(copies[5:7], list(given[5:7])), "who holds each quarter hour, and how full each day is"
        late, full = late + (cost > 0), full + (cost > 0 and (given[6] >= given[3]).any())
        return cost

    monkeypatch.setattr(least, "cheapest", by_both)
    for seed in range(80):
        least.least_lateness(compile_problem(made_up_week(seed)))
    assert late > 15 and full > 10, "weeks with nothing late, or no full day, compare little"
