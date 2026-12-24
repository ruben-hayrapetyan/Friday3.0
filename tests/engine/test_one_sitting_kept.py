"""Work for one sitting gets its space (24 Dec). Priya's three hours of grading, due Sunday, were left out of her week
though it had several three-hour gaps: work that can be split had been given a part of each, and the search moves or
lets go one piece at a time, so it couldn't clear one again. Locking the grading on Saturday morning cost the week
nothing. Now each day's best space for it is tried, the work that was there put back round it, and the rest settles
while it stays."""

import numpy as np
import pytest

from friday.engine.chain import breaks_protection
from friday.engine.compile import Compiled, compile_problem
from friday.engine.construct import construct
from friday.engine.kernel import init_state, new_state, protected_items, set_owner
from friday.engine.sampler import anneal
from friday.engine.scheduler import clearable_runs, schedule, sittings_placed, stage_values, valid
from tests.engine.configs import fast
from tests.engine.helpers import MON10, at, item, problem

RULES = ["late_work", "late_tasks", "soft_late", "unscheduled"]
NOW = np.zeros(1, dtype=np.int64)
SPLIT = range(6, 18)  # three hours of reading, in the middle of a six-hour day: an hour and a half free on each side


def grading(**fields: object):  # noqa: ANN201
    given = {"title": "Grading", "duration_units": 12, "due_utc": at(0, "16:00"), "shape": "one_sitting"}
    return item("errand", 1, **{**given, "max_chunk_units": None, **fields})


def reading(**fields: object):  # noqa: ANN201
    given = {"title": "Reading", "duration_units": 12, "due_utc": at(0, "16:00"), "shape": "split"}
    return item("reading", 2, **{**given, "min_chunk_units": 2, **fields})


def day(*items: object, **build: object) -> Compiled:
    return compile_problem(problem(list(items), RULES, **{"slots": 24, **build}))


def owners(c: Compiled, **slots: object) -> np.ndarray:
    owner = np.full(c.m.S, -1, dtype=np.int16)
    for key, where in slots.items():
        owner[list(where)] = c.keys.index(key.replace("item_", "item:"))  # type: ignore[call-overload]
    return owner


def held(c: Compiled, owner: np.ndarray, key: str) -> list[int]:
    return [int(s) for s in np.flatnonzero(owner == c.keys.index(key))]


def placed(c: Compiled, owner: np.ndarray, steps: int = 200) -> np.ndarray:
    return sittings_placed(c, owner, fast(chains=4), steps, NOW)


def test_it_gets_a_space_and_the_work_that_was_there_goes_back_round_it() -> None:
    c = day(grading(), reading())
    start = owners(c, item_2=SPLIT)
    assert not held(c, construct(c, start), "item:1"), "no gap holds it: only clearing one can"
    after = placed(c, start)
    assert valid(c, after)
    mine = held(c, after, "item:1")
    assert len(mine) == 12 and mine == list(range(mine[0], mine[0] + 12)), "all of it, in one piece"
    assert len(held(c, after, "item:2")) == 12, "and nothing lost for it"
    assert stage_values(c, after) < stage_values(c, start)


def test_a_replan_gives_it_its_space_too() -> None:
    """A long sitting added to a day already planned, whole search included, with next to no luck to help it."""
    given = problem([grading(), reading()], RULES, slots=24, current={2: [(MON10 + 6 * 15, MON10 + 18 * 15)]})
    result = schedule(given, fast(steps=200, fallback=False), warm=True)
    assert len(result.plan.get("item:1", ())) == 12 and len(result.plan["item:2"]) == 12


def test_a_plan_made_afresh_does_too(monkeypatch: pytest.MonkeyPatch) -> None:
    from friday.engine import scheduler

    given = problem([grading(), reading()], RULES, slots=24)
    built = scheduler.prepare_start(given)
    built.owner[:] = owners(built.c, item_2=SPLIT)
    monkeypatch.setattr(scheduler, "prepare_start", lambda *_: built)
    result = schedule(given, fast(steps=200, fallback=False))
    assert len(result.plan.get("item:1", ())) == 12 and len(result.plan["item:2"]) == 12


def test_nothing_changes_when_it_already_has_its_time_or_nothing_is_left_out() -> None:
    c = day(grading(), reading())
    start = owners(c, item_1=range(12), item_2=range(12, 24))
    assert placed(c, start) is start, "the plan as it was, and no search made for it"
    c = day(reading())
    start = owners(c, item_2=SPLIT)
    assert placed(c, start) is start


def test_work_due_that_would_be_late_for_it_keeps_its_time() -> None:
    """Four and a half hours for six hours of work: the assignment's deadline comes first, as before."""
    homework = item("assignment", 2, title="Homework", duration_units=12, due_utc=at(0, "14:30"), importance=5)
    c = day(grading(due_utc=at(0, "14:30")), homework, slots=18)
    start = owners(c, item_2=range(6, 18))
    assert protected_items(c.m, start).any()
    assert placed(c, start) is start


def test_what_you_placed_yourself_a_meal_and_another_sitting_are_never_moved_for_it() -> None:
    from friday.planner.build import Pin

    where = (MON10 + 11 * 15, MON10 + 13 * 15)
    for kind in ("locked", "preferred"):
        c = day(grading(), reading(duration_units=2), pins=[Pin(2, *where, kind)])
        assert clearable_runs(c, owners(c, item_2=(11, 12)), "item:1") == [], kind
    lunch = item("routine", 2, title="Lunch", min_units=2, ideal_units=2, max_units=2, release_utc=at(0, "12:45"),
                 due_utc=at(0, "13:15"))  # fmt: skip
    c = day(grading(), lunch)
    assert clearable_runs(c, owners(c, item_2=(11, 12)), "item:1") == []
    c = day(grading(), item("errand", 2, title="Call", duration_units=2, shape="one_sitting"))
    assert clearable_runs(c, owners(c, item_2=(11, 12)), "item:1") == []


def test_it_takes_the_space_that_puts_out_the_least_of_those_on_time() -> None:
    c = day(grading(duration_units=8), reading(duration_units=10))
    other = {*range(2, 8), *range(14, 18)}  # free: 0-1, 8-13, 18-23
    (run,) = clearable_runs(c, owners(c, item_2=other), "item:1")
    assert len(run) == 8 and len(set(run) & other) == 2


def test_two_left_out_each_get_theirs() -> None:
    c = day(grading(duration_units=8), item("errand", 3, title="Report", duration_units=8, due_utc=at(0, "16:00"),
            shape="one_sitting", max_chunk_units=None), reading(duration_units=8))  # fmt: skip
    after = placed(c, owners(c, item_2=[*range(4, 8), *range(14, 18)]))
    assert valid(c, after)
    assert len(held(c, after, "item:1")) == 8 and len(held(c, after, "item:3")) == 8


def test_while_the_rest_settles_the_sitting_stays_deadline_or_none() -> None:
    """Its place costs a preference at most: any search that may let it go does, for a moment's gain elsewhere."""
    for due in (at(0, "16:00"), None):
        c = day(grading(due_utc=due), reading())
        start = owners(c, item_1=range(6, 18), item_2=[*range(0, 6), *range(18, 24)])
        guard = np.zeros(c.m.I, dtype=bool)
        guard[c.keys.index("item:1")] = True
        config = fast(chains=2).sampler
        for outcome in anneal(c, start, guard, config, steps=20_000, warm=False, warm_t0=0.01):
            assert len(held(c, outcome.owner, "item:1")) == 12
        st = new_state(c.m)
        init_state(c.m, st, start)
        set_owner(c.m, st, 6, -1)
        touched = np.array([c.keys.index("item:1")], dtype=np.int64)
        assert breaks_protection(c.m, st, guard, touched, 1), "a slot fewer isn't allowed it"
        assert not breaks_protection(c.m, st, np.zeros(c.m.I, dtype=bool), touched, 1)


def test_a_stopped_search_tries_no_more_spaces() -> None:
    c = day(grading(), reading())
    start = owners(c, item_2=SPLIT)
    assert sittings_placed(c, start, fast(), 200, np.ones(1, dtype=np.int64)) is start


# How long it's tried for (24 Dec, the audit: a full fortnight and a backlog of errands with no room took 30 to 40
# seconds a replan, not 3: every one of the 25 had a search of its own, each time, and none got in)


def errands_and_reading(n: int, **more: object) -> Compiled:
    """A six-hour day filled by a reading that matters more than any of `n` undated one-hour errands."""
    errands = [
        item("errand", 10 + k, title=f"Errand {k}", duration_units=4, max_chunk_units=None, importance=0.2)
        for k in range(n)
    ]
    long = {"title": "Reading", "duration_units": 24, "shape": "split", "importance": 3.0}
    return day(item("reading", 2, **long, min_chunk_units=2), *errands, *more.get("more", ()))  # type: ignore[misc]


def searches(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    from friday.engine import scheduler

    made: list[int] = []

    def counted(c: Compiled, *rest: object, **named: object):  # noqa: ANN202
        made.append(1)
        return anneal(c, *rest, **named)  # type: ignore[arg-type]

    monkeypatch.setattr(scheduler, "anneal", counted)
    return made


@pytest.mark.parametrize("n", [5, 12, 40])
def test_a_backlog_with_no_room_is_tried_a_few_times_whatever_its_length(
    monkeypatch: pytest.MonkeyPatch, n: int
) -> None:
    c = errands_and_reading(n)
    start = owners(c, item_2=range(24))
    made = searches(monkeypatch)
    after = placed(c, start)
    assert len(held(c, after, "item:2")) == 24, "nothing gained: the reading keeps its day"
    assert 0 < len(made) <= 3


def test_what_is_due_and_what_matters_is_tried_before_the_backlog(monkeypatch: pytest.MonkeyPatch) -> None:
    matters = item("errand", 90, title="Passport", duration_units=4, max_chunk_units=None, importance=5.0)
    c = errands_and_reading(12, more=[matters])
    searches(monkeypatch)
    after = placed(c, owners(c, item_2=range(24)))
    assert len(held(c, after, "item:90")) == 4, "added last, and an hour of the reading makes way for it"


def test_each_one_that_gets_in_earns_more_tries(monkeypatch: pytest.MonkeyPatch) -> None:
    """Six hours of a reading that matters little, and five errands that matter more: all five get in, not three."""
    errands = [
        item("errand", 10 + k, title=f"Errand {k}", duration_units=4, max_chunk_units=None, importance=3.0)
        for k in range(5)
    ]
    c = day(item("reading", 2, title="Reading", duration_units=24, shape="split", min_chunk_units=2, importance=0.2),
            *errands)  # fmt: skip
    after = placed(c, owners(c, item_2=range(24)))
    assert [len(held(c, after, f"item:{10 + k}")) for k in range(5)] == [4] * 5


@pytest.mark.parametrize("its_own", [True, False])
def test_the_rest_settles_with_weights_of_its_own_where_given(monkeypatch: pytest.MonkeyPatch, its_own: bool) -> None:
    """The big move costs forty small ones and gains nothing here: the space is already cleared (24 Dec)."""
    from dataclasses import replace

    from friday.engine import scheduler

    seen: list[dict[str, float]] = []

    def watched(c: Compiled, starts: list, guards: list, sampler, *rest: object):  # noqa: ANN001, ANN202
        seen.append(sampler.move_weights)
        return anneal(c, starts, guards, sampler, *rest)  # type: ignore[arg-type]

    monkeypatch.setattr(scheduler, "anneal", watched)
    c, config = day(grading(), reading()), fast(chains=4)
    settling = config.sampler.move_weights | {"remake": 0.0}
    sittings_placed(
        c, owners(c, item_2=SPLIT), replace(config, settling_weights=settling if its_own else None), 200, NOW
    )
    assert seen and all(w == (settling if its_own else config.sampler.move_weights) for w in seen)
