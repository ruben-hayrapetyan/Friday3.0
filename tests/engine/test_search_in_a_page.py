"""The Rust search as a page has it (engine/native.py InAPage, change 1): in a memory of its own, so what it works on is
taken over in one block and brought back. Here the same Rust, built for this computer, behind the same copying: the
page's side, web/src/page/search.ts, is asked in a real Chrome (web/e2e/in-page.mjs)."""

import ctypes
import sys
from typing import Any

import numpy as np
import pytest

from friday.core import together
from friday.engine import native
from friday.engine.compile import compile_problem
from friday.engine.kernel import new_state
from friday.engine.native import InAPage
from friday.engine.scheduler import schedule
from tests.engine import rust_search
from tests.engine.configs import fast
from tests.engine.made_up import made_up_week
from tests.engine.plans import random_plan


class APage:
    """What web/src/page/search.ts does: room in the search's memory, and the block taken there and back."""

    memory = ctypes.create_string_buffer(8)

    def __init__(self) -> None:
        self.lib = ctypes.CDLL(str(rust_search.library()))
        self.calls: list[str] = []

    def room(self, size: int) -> int:
        self.memory = ctypes.create_string_buffer(b"\xff" * (size + 8), size + 8)  # nothing of a call before is left
        return -(-ctypes.addressof(self.memory) // 8) * 8

    def run(self, name: str, kinds: str, values: list[Any], block: np.ndarray) -> float:
        self.calls.append(name)
        base = -(-ctypes.addressof(self.memory) // 8) * 8
        ctypes.memmove(base, block.ctypes.data, block.nbytes)
        as_c = {"p": lambda v: ctypes.c_void_p(base + v), "f": ctypes.c_double, "i": ctypes.c_int64}
        function = getattr(self.lib, name)
        function.restype = ctypes.c_double if name == "friday_run_chain" else ctypes.c_int64
        said = function(*[as_c[kind](v) for kind, v in zip(kinds, values, strict=True)])
        ctypes.memmove(block.ctypes.data, base, block.nbytes)
        return float(said)


@pytest.mark.parametrize("seed", range(12))
def test_a_page_makes_the_same_plan(seed: int, monkeypatch: pytest.MonkeyPatch) -> None:
    p, config = made_up_week(seed), fast(steps=4000, seed=seed, fallback=False)
    here = schedule(p, config)
    page = APage()
    rust_search.in_place_of_numba(monkeypatch, InAPage(page))
    monkeypatch.setattr(together, "THREADS", False)  # a page has none, and the search one memory
    there = schedule(p, config)
    assert (there.plan, there.evaluation.rule_totals) == (here.plan, here.evaluation.rule_totals)
    assert {"friday_init_state", "friday_run_chain"} <= set(page.calls), "it was asked"


def test_what_a_call_changes_comes_back_and_the_week_itself_is_left_alone() -> None:
    c = compile_problem(made_up_week(3))
    owner = c.owner_from_plan(random_plan(c.problem, np.random.default_rng(1), 0.6))
    mine, theirs = new_state(c.m), new_state(c.m)
    before = [np.array(a) for a in c.m if isinstance(a, np.ndarray)]
    InAPage(APage()).init_state(c.m, theirs, owner)
    rust_search.rust().init_state(c.m, mine, owner)
    for a, b in zip((*mine[:-1], *mine[-1]), (*theirs[:-1], *theirs[-1]), strict=True):
        assert np.array_equal(a, b)
    after = [a for a in c.m if isinstance(a, np.ndarray)]
    assert all(np.array_equal(a, b) for a, b in zip(before, after, strict=True))


class Kept:
    """A page that changes nothing but what it's told to, and says what it was given."""

    def __init__(self, change: Any = lambda block: None) -> None:
        self.change = change

    def room(self, size: int) -> int:
        self.size = size
        return 65536

    def run(self, name: str, kinds: str, values: list[Any], block: np.ndarray) -> float:
        self.given = (name, kinds, list(values), block.copy())
        self.change(block)
        return 3.0


def test_each_array_begins_at_an_even_eight_and_one_given_twice_is_there_once() -> None:
    page = Kept()
    small, whole = np.array([1, 2, 3], np.uint8), np.array([7.5], np.float64)
    assert InAPage(page).call("x", small, whole, small, 5, 2.5) == 3
    name, kinds, values, block = page.given
    assert (name, kinds, values) == ("friday_x", "pppif", [0, 8, 0, 5, 2.5])
    assert page.size == len(block) == 16 and block[:3].tolist() == [1, 2, 3]


def test_one_with_nothing_in_it_and_one_that_may_not_be_changed_pass() -> None:
    fixed = np.array([4, 5], np.int64)
    fixed.setflags(write=False)
    page = Kept(lambda block: block.__setitem__(slice(None), 9))
    InAPage(page).call("x", np.empty(0, np.int64), fixed)
    assert fixed.tolist() == [4, 5]


def test_one_in_pieces_is_refused_rather_than_read_wrong() -> None:
    with pytest.raises(ValueError, match="one run"):
        InAPage(Kept()).call("x", np.zeros((4, 4))[:, 1])


def test_a_page_whose_search_is_there_plans_with_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, native.PAGES, APage())

    def init_state() -> None: ...

    def another() -> None: ...

    kernel = native.compiler()
    assert isinstance(kernel(init_state).__self__, InAPage)
    assert kernel(another).__wrapped__ is another, "the rest is the Python it's written in"
    monkeypatch.delitem(sys.modules, native.PAGES)  # as anywhere else, the page's own Friday included
    assert not isinstance(getattr(native.compiler()(init_state), "__self__", None), InAPage)
