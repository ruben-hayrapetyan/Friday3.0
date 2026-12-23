"""23 Dec, the audit: a time you gave a to-do yourself, dragged there or being timed there, stays its own through what
only says where Friday may place it: a rule's ban, a day whose pace has no room for open-ended work, the days before
another course's exam. Your own "not before", an event and the night still win. The rest of it goes by the rules."""

import pytest

from friday.core.pace import DayScales
from friday.engine.checker import check
from friday.engine.evaluate import evaluate
from friday.engine.problem import Problem
from friday.engine.prune import prune
from tests.engine.helpers import at, item, problem

BAN = dict(type="time_preference", name="no_mornings", params=dict(end="12:00", price="forbid"))
HOW = ["preferred", "held"]


def placed(p: Problem, how: str, slots: range = range(2, 6)) -> tuple[frozenset[int], set[int]]:
    """The time you gave item 1, `how`, and the slots it may use after."""
    one = p.items["item:1"]
    setattr(one, how, frozenset(slots))
    one.current = one.current | frozenset(slots)
    prune(p)
    return frozenset(slots), set(one.allowed)


@pytest.mark.parametrize("how", HOW)
def test_a_rules_ban_leaves_your_time(how: str) -> None:
    p = problem([item("assignment", 1, duration_units=8)], extra=[BAN], slots=24)
    assert not set(p.items["item:1"].allowed) & set(range(8))  # 10am to noon is banned
    mine, may = placed(p, how)
    assert mine <= may and not (set(range(8)) - mine) & may


@pytest.mark.parametrize("how", HOW)
def test_a_pace_with_no_open_ended_work_leaves_your_time(how: str) -> None:
    p = problem([item("side_project", 1)], ["open_value"], slots=24, scales=[DayScales(open_value_slopes=0.0)])
    assert p.items["item:1"].allowed == ()
    mine, may = placed(p, how)
    assert may == mine


@pytest.mark.parametrize("how", HOW)
def test_exam_focus_leaves_your_time_and_holds_off_the_rest(how: str) -> None:
    p = problem([item("assignment", 1, duration_units=8)], slots=24)
    p.items["item:1"].focus_utc = at(0, "14:00")
    mine, may = placed(p, how)
    assert may == mine | set(range(16, 24))


@pytest.mark.parametrize("how", HOW)
def test_your_own_not_before_and_an_event_still_win(how: str) -> None:
    lecture = item("class", 2, title="Lecture", start_utc=at(0, "11:00"), end_utc=at(0, "11:15"),
                   buffer_before_min=0, buffer_after_min=0)  # fmt: skip
    p = problem([item("assignment", 1, duration_units=8, release_utc=at(0, "10:45")), lecture], slots=24)
    _, may = placed(p, how)
    assert may & set(range(2, 6)) == {3, 5}  # 10:30 is before it, 11:00 is the lecture


def test_open_ended_work_youre_timing_costs_to_move_and_its_old_places_dont() -> None:
    # Placed afresh each plan, an open-ended to-do has nothing holding it where it was, but for the time being timed.
    p = problem([item("side_project", 1)], ["minimize_changes"], slots=24)
    one = p.items["item:1"]
    one.current = frozenset(range(8, 12))
    assert evaluate(p, {}).stage_values == {"deadlines": 0, "wellbeing": 0, "preferences": 0}
    placed(p, "held", range(0, 2))
    given_up = evaluate(p, {})
    assert sum(given_up.stage_values.values()) > 0
    assert sum(evaluate(p, {"item:1": (0, 1)}).stage_values.values()) == 0


def test_what_youre_timing_keeps_a_stretch_shorter_than_its_shortest_piece() -> None:
    """A class in half an hour, and a shortest piece of 45 minutes: with no piece allowed there, it lost its time."""
    lecture = item("class", 2, title="Lecture", start_utc=at(0, "10:30"), end_utc=at(0, "11:30"),
                   buffer_before_min=0, buffer_after_min=0)  # fmt: skip
    essay = item("assignment", 1, duration_units=8, min_chunk_units=3)
    p = problem([essay, lecture], slots=24, hold=(1, at(0, "10:00"), at(0, "10:30")))
    assert p.items["item:1"].min_chunk == 2
    assert check(p, {"item:1": (0, 1, *range(6, 12))}) == []
    free = problem([essay], slots=24, hold=(1, at(0, "10:00"), at(0, "10:30")))
    assert free.items["item:1"].min_chunk == 3  # with room to run on, a piece is as long as ever
