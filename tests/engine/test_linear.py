"""Linear programs (engine/linear.py): the answer is right, and said the same way every time."""

import numpy as np
import pytest
from ortools.linear_solver import pywraplp

from friday.engine.linear import NO_LIMIT, LinearProgram, total


def test_the_least_cost_that_holds_everything() -> None:
    """Six hours over two days of at most four each, the second day dearer: four and two."""
    lp = LinearProgram()
    first, second = lp.number(4), lp.number(4)
    lp.hold(total([first, second]), low=6, high=6)
    cost, chosen = lp.minimize({first: 1.0, second: 2.5})
    assert cost == pytest.approx(9) and list(chosen) == pytest.approx([4, 2])


def test_a_number_without_a_limit_and_a_row_held_on_one_side() -> None:
    lp = LinearProgram()
    free, most = lp.number(), lp.number(3)
    lp.hold({free: 1.0, most: 2.0}, low=10)
    assert lp.minimize({free: 1.0})[0] == pytest.approx(4)
    lp.hold({free: 1.0}, high=6)
    lp.hold({free: 1.0}, low=5, high=NO_LIMIT)
    assert lp.minimize({free: 1.0, most: 1.0})[0] == pytest.approx(7.5)  # 5 of one, 2.5 of the other


def test_minimized_again_after_more_is_held() -> None:
    """As the allocator does: the least lateness first, then held there while the shape is chosen."""
    lp = LinearProgram()
    on_time, late = lp.number(5), lp.number(9)
    lp.hold(total([on_time, late]), low=8, high=8)
    least, _ = lp.minimize({late: 3.0})
    assert least == pytest.approx(9)
    lp.hold({late: 3.0}, high=least)
    assert list(lp.minimize({on_time: 10.0})[1]) == pytest.approx([5, 3])


def test_nothing_to_hold() -> None:
    lp = LinearProgram()
    assert lp.number(2) == 0
    assert lp.minimize({0: -1.0})[0] == pytest.approx(-2)


def test_nothing_to_choose() -> None:
    """A week with no to-dos: scipy refuses a program with no numbers in it (25 Dec, the every-device line's check)."""
    lp = LinearProgram()
    cost, chosen = lp.minimize({})
    assert cost == 0 and len(chosen) == 0
    lp.hold({}, low=0, high=4)
    assert lp.minimize({})[0] == 0
    lp.hold({}, low=2)  # nothing can come to two
    with pytest.raises(RuntimeError, match="wasn't solved"):
        lp.minimize({})


def test_what_cant_be_held_is_said() -> None:
    lp = LinearProgram()
    lp.hold(total([lp.number(1)]), low=2)
    with pytest.raises(RuntimeError, match="wasn't solved"):
        lp.minimize({0: 1.0})


def test_it_never_prints(capfd: pytest.CaptureFixture[str]) -> None:
    """20 Nov: HiGHS wrote its banner on every solve, into the server's log."""
    lp = LinearProgram()
    lp.hold(total([lp.number(1), lp.number(1)]), low=1)
    lp.minimize({0: 1.0})
    assert "".join(capfd.readouterr()) == ""


@pytest.mark.parametrize("seed", range(20))
def test_as_cheap_as_another_solver_makes_it(seed: int) -> None:
    """Made-up programs of the allocator's kind, by GLOP, a solver of its own."""
    rng = np.random.default_rng(seed)
    ours, theirs = LinearProgram(), pywraplp.Solver.CreateSolver("GLOP")
    items, days = int(rng.integers(2, 12)), int(rng.integers(3, 20))
    need, room = rng.integers(1, 30, items), rng.integers(2, 20, days)
    price = rng.integers(0, 50, (items, days)).astype(float)
    mine = [[ours.number(float(need[i])) for _ in range(days)] + [ours.number()] for i in range(items)]
    other = [[theirs.NumVar(0, float(need[i]), "") for _ in range(days)] + [theirs.NumVar(0, theirs.infinity(), "")]
             for i in range(items)]  # fmt: skip
    for i in range(items):
        ours.hold(total(mine[i]), low=float(need[i]), high=float(need[i]))
        theirs.Add(theirs.Sum(other[i]) == float(need[i]))
    for d in range(days):
        ours.hold(total(mine[i][d] for i in range(items)), high=float(room[d]))
        theirs.Add(theirs.Sum([other[i][d] for i in range(items)]) <= float(room[d]))
    cost = lambda i, d: 1000.0 if d == days else price[i, d]  # noqa: E731 — the last is what's left out
    theirs.Minimize(theirs.Sum([cost(i, d) * other[i][d] for i in range(items) for d in range(days + 1)]))
    assert theirs.Solve() == pywraplp.Solver.OPTIMAL
    best, chosen = ours.minimize({mine[i][d]: cost(i, d) for i in range(items) for d in range(days + 1)})
    assert best == pytest.approx(theirs.Objective().Value())
    assert best == pytest.approx(sum(cost(i, d) * chosen[mine[i][d]] for i in range(items) for d in range(days + 1)))
    again = ours.minimize({mine[i][d]: cost(i, d) for i in range(items) for d in range(days + 1)})
    assert np.array_equal(chosen, again[1])
