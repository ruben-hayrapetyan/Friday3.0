"""23 Dec, the audit: a to-do that more than 63 others wait for. The list of what a move touches had room for 64 items,
so the ones past it weren't looked at again after the move: a wait broken there went unseen, and the search kept a plan
the check then refused. The list has room for every item."""

import numpy as np
import pytest

from friday.core.settings import DEFAULT_MOVE_WEIGHTS
from friday.engine.checker import check
from friday.engine.compile import Compiled, compile_problem
from friday.engine.moves import add_dependents, touched_items
from friday.engine.sampler import sample
from friday.planner.build import Dependency
from tests.engine.helpers import item, problem


def many(n: int) -> tuple[Compiled, np.ndarray]:
    """An hour's work, `n` short steps that all wait for it, and a plan of them that breaks no wall."""
    first = item("assignment", 1, duration_units=4)
    rest = [item("chore", 100 + k, title=f"Step {k}", duration_units=1) for k in range(n)]
    p = problem([first, *rest], deps=[Dependency(r.id, 1) for r in rest], slots=None, days=3, fine_days=3,
                cap_hours=20)  # fmt: skip
    c = compile_problem(p)
    free = [s for s in range(p.grid.S) if c.m.allowed[0, s]]
    owner = np.full(c.m.S, -1, dtype=np.int16)
    owner[free[:4]] = 0
    owner[free[8]] = n  # the last one waiting, soon after it: the one the list had no room for
    for k in range(1, n):
        owner[free[30 + k]] = k
    assert check(p, c.plan_from_owner(owner)) == []
    return c, owner


@pytest.mark.parametrize("n", [62, 63, 90])
def test_every_item_waiting_on_a_moved_one_is_looked_at_again(n: int) -> None:
    c, _ = many(n)
    touched = touched_items(c.m)
    touched[0] = 0
    assert sorted(touched[: add_dependents(c.m, touched, 1)]) == list(range(n + 1))


@pytest.mark.parametrize("seed", range(4))
def test_a_search_never_breaks_a_wait_it_didnt_look_at(seed: int) -> None:
    c, owner = many(90)
    found = sample(c, owner, temperature=1.0, steps=2_000, seed=seed, move_weights=DEFAULT_MOVE_WEIGHTS)
    assert check(c.problem, c.plan_from_owner(found)) == []
