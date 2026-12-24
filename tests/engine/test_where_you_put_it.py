"""23 Dec, the audit: a time you gave a to-do yourself, dragged there or being timed there, stays its own through what
only says where Friday may place it: a rule's ban, a day whose pace has no room for open-ended work, the days before
another course's exam. Your own "not before", an event and the night still win. The rest of it goes by the rules."""

import pytest
from ortools.sat.python import cp_model

from friday.core.pace import DayScales
from friday.engine.checker import check
from friday.engine.compile import compile_problem
from friday.engine.cpsat_deadlines import DeadlineModel
from friday.engine.evaluate import evaluate
from friday.engine.kernel import init_state, new_state, total_violations
from friday.engine.problem import Problem
from friday.engine.prune import prune
from friday.engine.scheduler import schedule
from tests.engine.configs import fast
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


def lecture_at(start: str, end: str, item_id: int = 2):  # noqa: ANN201
    return item("class", item_id, title="Lecture", start_utc=at(0, start), end_utc=at(0, end), buffer_before_min=0,
                buffer_after_min=0)  # fmt: skip


def agreed(p: Problem, plan: dict[str, tuple[int, ...]]) -> list[str]:
    """What's wrong with a plan by the checker, the kernel and CP-SAT saying the same."""
    c = compile_problem(p)
    st = new_state(c.m)
    init_state(c.m, st, c.owner_from_plan(plan))
    found = check(p, plan)
    assert int(total_violations(c.m, st)) == len(found), (plan, found)
    model, chosen = DeadlineModel(p), {(key, s) for key, slots in plan.items() for s in slots}
    for var, value in model.x.items():
        model.m.add(value == int(var in chosen))
    can_be = cp_model.CpSolver().solve(model.m) in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    assert can_be == (not found), (plan, found)
    return [v.code for v in found]


def test_what_youre_timing_keeps_a_stretch_shorter_than_its_shortest_piece() -> None:
    """A class in half an hour, and a shortest piece of 45 minutes: with no piece allowed there, it lost its time. Only
    the piece you're on may be that short (24 Dec, the audit: its shortest piece was lowered for the whole to-do, and
    the rest of an essay never under an hour went in 45-minute pieces while its timer ran)."""
    essay = item("assignment", 1, duration_units=8, min_chunk_units=3)
    hold = (1, at(0, "10:00"), at(0, "10:30"))
    p = problem([essay, lecture_at("10:30", "11:30")], slots=24, hold=hold)
    assert agreed(p, {"item:1": (0, 1, *range(6, 12))}) == []
    assert agreed(p, {"item:1": (0, 1, *range(6, 10), *range(12, 14))})  # the last piece is half an hour
    assert agreed(p, {"item:1": (0, *range(6, 13))})  # nor is the one you're on shorter than the time there
    free = problem([essay], slots=24, hold=hold)
    assert agreed(free, {"item:1": (0, 1, *range(6, 12))})  # with room to run on, a piece is as long as ever


def test_a_to_do_for_one_sitting_youre_timing_keeps_the_time_before_a_class() -> None:
    """What doesn't fit before the class is one piece after it (24 Dec, the audit: no part of it was allowed before
    the class, so the bank's call was planned over the errand you were on)."""
    errand = item("errand", 1, duration_units=8, max_chunk_units=None, shape="one_sitting")
    hold = (1, at(0, "10:00"), at(0, "10:30"))
    p = problem([errand, lecture_at("10:45", "11:30")], slots=24, hold=hold)
    assert agreed(p, {"item:1": (0, 1, 2, *range(6, 11))}) == []
    assert agreed(p, {"item:1": (0, 1, *range(6, 12))})  # it stops short of the class, with time left before it
    assert agreed(p, {"item:1": (0, 1, 2, *range(6, 8), *range(12, 15))})  # the rest in two
    whole = problem([errand, lecture_at("12:00", "13:00")], slots=24, hold=hold)
    assert whole.items["item:1"].shape == "one_sitting"  # it fits before the class: whole
    assert agreed(whole, {"item:1": tuple(range(8))}) == []


@pytest.mark.parametrize("shape", ["split", "one_sitting"])
def test_every_way_of_planning_agrees_on_the_piece_youre_on(shape: str) -> None:
    """The start built from nothing, the annealer, CP-SAT and the checker hold one rule: with nothing else to do, the
    time you're on is in the plan and the rest is one piece or more, none too short."""
    essay = item("assignment", 1, duration_units=9, min_chunk_units=4, shape=shape, due_utc=at(0, "16:00"))
    talks = [lecture_at("10:30", "11:30"), lecture_at("12:15", "13:00", 3)]  # 45 minutes between them
    p = problem([essay, *talks], ["late_work", "minimize_changes"], slots=24, hold=(1, at(0, "10:00"), at(0, "10:30")))
    for config in (fast(4000, chains=2), fast(4000, chains=2, fallback=False)):
        plan = schedule(p, config).plan["item:1"]
        assert {0, 1} <= set(plan) and len(plan) == 9, plan
        assert not set(plan) & {6, 7, 8}, plan  # three quarter hours are too few for a piece of an hour
    assert not agreed(p, {"item:1": plan})
