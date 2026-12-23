"""The graph of what waits for what (engine/waits.py, 23 Nov): a topological order that prefers the earliest deadline
among what's ready, and loops found rather than planned."""

from friday.engine.waits import Waits, loops, topological
from friday.planner.build import Dependency
from tests.engine.helpers import item, problem


def test_nothing_comes_before_what_it_waits_for_and_deadlines_order_the_rest() -> None:
    # essay waits for outline, which waits for reading; quiz waits for nothing. Preferred by deadline: essay first.
    waits = Waits({"essay": ("outline",), "outline": ("reading",), "reading": (), "quiz": ()})
    order, circles = topological(waits, ["essay", "quiz", "outline", "reading"])
    assert order == ["quiz", "reading", "outline", "essay"]  # quiz is ready and preferred; the chain in its order
    assert circles == []


def test_a_loop_is_found_and_what_waits_for_it_is_not_in_it() -> None:
    waits = Waits({"a": ("b",), "b": ("a",), "c": ("a",), "d": ()})
    order, circles = topological(waits, ["a", "b", "c", "d"])
    assert order == ["d"]  # nothing in or behind the loop can be placed
    assert circles == [["a", "b"]]
    assert loops(waits, ["a", "b", "c"]) == [["a", "b"]]


def test_waiting_for_itself_is_a_loop() -> None:
    assert loops(Waits({"a": ("a",)}), ["a"]) == [["a"]]


# 23 Dec, the audit: a wait said twice ("after the reading", and the same reading a step of a project waited on whole)


def test_a_wait_said_twice_is_one_wait() -> None:
    # Counted once but taken off twice, it was ready while another it waits for wasn't done: 8 placed before 7.
    p = problem([item("assignment", 1), item("assignment", 2), item("assignment", 3)], slots=None, days=2,
                deps=[Dependency(3, 1), Dependency(3, 1, fraction=0.5), Dependency(3, 2)])  # fmt: skip
    order, circles = topological(Waits.of(p), ["item:1", "item:3", "item:2"])
    assert order == ["item:1", "item:2", "item:3"] and circles == []
    assert Waits.of(p).dependents()["item:1"] == ["item:3"]


def test_a_graph_given_with_a_wait_twice_is_ordered_all_the_same() -> None:
    order, _ = topological(Waits({"a": (), "b": (), "c": ("a", "a", "b")}), ["a", "c", "b"])
    assert order == ["a", "b", "c"]
