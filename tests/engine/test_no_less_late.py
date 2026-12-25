"""Proven that no plan is less late (25 Dec, the user's yes to saying "No plan can make this less late."): never said of
a plan another one beats, by every late hour counted in full."""

import pytest

from friday.engine.checker import check
from friday.engine.compile import compile_problem
from friday.engine.late_anyway import count_in_full, weigh_late_anyway
from friday.engine.scheduler import no_less_late
from tests.bench.generator import tiny
from tests.engine.brute import every_assignment
from tests.engine.helpers import MON10, at, plan, problem
from tests.engine.test_late_anyway import LATE, work
from tests.engine.test_least import lateness
from tests.scenarios.common import MON, TUE, days, run


def said(p, placed) -> bool:  # noqa: ANN001
    c = compile_problem(p)
    return no_less_late(c, c.owner_from_plan(placed))


def test_what_cant_be_sooner_is_proven_and_nothing_late_isnt_a_proof() -> None:
    p = problem([work(1, 5, at(0, "11:00"))], LATE, slots=8)
    assert said(p, plan(item_1=(0, 1, 2, 3, 4)))
    assert not said(p, plan(item_1=(0, 1, 2, 3, 5)))  # one quarter hour later than need be
    fits = problem([work(1, 4, at(0, "11:00"))], LATE, slots=8)
    assert not said(fits, plan(item_1=(0, 1, 2, 3)))


def test_the_search_says_it_of_its_own_plan() -> None:
    late = run(problem([work(1, 5, at(0, "11:00"))], LATE, slots=8))
    assert late.no_less_late
    assert not run(problem([work(1, 4, at(0, "11:00"))], LATE, slots=8)).no_less_late


def test_a_paper_late_for_the_homeworks_sake_isnt_called_the_least_late() -> None:
    """Friday keeps the homework on time (engine/late_anyway.py), though the hours late, all counted, would be fewer
    with it late: "no plan can make this less late" isn't true of that."""
    p = problem([work(1, 120, at(TUE, "09:00"), min_chunk_units=2, importance=5), work(2, 11, at(TUE, "10:00"))],
                LATE, now=at(MON, "18:00"), **days(7))  # fmt: skip
    assert not run(p).no_less_late


def test_asking_leaves_the_problem_as_it_was() -> None:
    p = problem([work(1, 2, MON10 - 1440), work(2, 2, at(0, "11:00"))], LATE, slots=8)
    before = p.items["item:1"].late_share
    assert before < 1 and said(p, plan(item_1=(0, 1), item_2=(2, 3)))
    assert p.items["item:1"].late_share == before


@pytest.mark.parametrize("seed", range(12))
def test_no_plan_it_is_said_of_is_beaten(seed: int) -> None:
    """Every plan of a small week tried: said only of those none is less late than."""
    p = tiny(seed, n_slots=7, n_items=3 if seed % 2 else 2).build()
    valid = [placed for placed in every_assignment(p) if not check(p, placed)]
    count_in_full(p)
    c = compile_problem(p)
    late = [lateness(c, placed) for placed in valid]
    weigh_late_anyway(p)
    order = sorted(range(len(valid)), key=late.__getitem__)
    for n in [*order[:4], *order[:: max(1, len(order) // 6)]]:
        assert not said(p, valid[n]) or 0 < late[n] == min(late)
