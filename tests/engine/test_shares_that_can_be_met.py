"""23 Dec, the audit: a week's share of work due past the plan's days is one the plan can meet.

A share is a promise in the deadlines stage: one that can't be met reads as late work when nothing is, and the plan then
gives up what it keeps when nothing is late (the evening before an optional event). A one-sitting to-do had been given
half its hour in each of two weeks; rounded each on their own, two shares came to more than the work there was; work
you put on the calendar yourself had its time cut to its share, to nothing when it had none. And what a weekly goal
sets aside before other work is placed is what's left of it, to the quarter hour over the week."""

from collections.abc import Sequence

import pytest

from friday.engine.allocator import Allocation, AllocatorInput, allocate, apply_quotas, quotas
from friday.engine.problem import DepSpec, EngineItem, Problem
from tests.engine.helpers import at, item, problem
from tests.engine.test_allocator import NOW, make_days, run, work

HORIZON = 14


def shares_of(items: Sequence[EngineItem], placed: dict[str, dict[int, float]],
              last: dict[str, dict[int, int]] | None = None) -> dict[str, dict[int, int]]:  # fmt: skip
    """The weekly shares when the allocator puts `placed` (item → day → units) inside the plan's two weeks."""
    inp = AllocatorInput(make_days(), list(items), [], NOW, HORIZON, at(HORIZON, "04:00"), last_quotas=last or {})
    units = {i.key: [placed.get(i.key, {}).get(d, 0.0) for d in range(28)] for i in items}
    return quotas(inp, list(items), units)


# One sitting: the whole of it in one week, or none


def call(need: int = 4) -> EngineItem:
    return work("call", need, 24, shape="one_sitting")


@pytest.mark.parametrize(
    "placed, wanted",
    [
        ({2: 2.0, 9: 2.0}, {0: 4}),  # half in each week: the first by whose end half of it is done
        ({2: 1.0, 9: 3.0}, {1: 4}),
        ({2: 1.0, 9: 0.5}, {}),  # most of it after the plan's days: left for then, not a part of it now
        ({9: 2.0}, {1: 4}),
        ({}, {}),
    ],
)
def test_a_one_sitting_to_do_is_shared_whole_or_not_at_all(placed: dict[int, float], wanted: dict[int, int]) -> None:
    assert shares_of([call()], {"call": placed}).get("call", {}) == wanted


def test_a_one_sitting_to_dos_week_holds_from_one_plan_to_the_next() -> None:
    # Near the half, a minute less free today would move it out of the plan and back (24 Nov, the user's Laundry).
    assert shares_of([call()], {"call": {9: 1.9}}, {"call": {1: 4}}) == {"call": {1: 4}}
    assert shares_of([call()], {"call": {9: 1.9}}) == {}
    assert shares_of([call()], {"call": {9: 0.9}}, {"call": {1: 4}}) == {}  # a whole quarter hour off: it moves
    assert shares_of([call()], {"call": {2: 1.9, 9: 2.1}}, {"call": {0: 4}}) == {"call": {0: 4}}


def test_a_one_sitting_to_do_is_never_cut_to_a_part_of_itself() -> None:
    items = [call(), work("paper", 40, 24)]
    allocation = Allocation({}, {}, [], {"call": {1: 4}, "paper": {0: 6}}, [])
    apply_quotas(items, allocation, at(HORIZON, "04:00"))
    assert [i.need for i in items] == [4, 6]


# Shares that add up


def test_shares_never_come_to_more_than_the_work_there_is() -> None:
    # 1.5 and 1.5 quarter hours of 3 round to 2 and 2, which no plan can hold.
    [shares] = shares_of([work("a", 3, 24)], {"a": {2: 1.5, 9: 1.5}}).values()
    assert sum(shares.values()) == 3
    [shares] = shares_of([work("a", 5, 24)], {"a": {2: 2.5, 9: 2.5}}, {"a": {0: 3, 1: 3}}).values()
    assert sum(shares.values()) == 5  # held from the last plan, they don't come to more either


def test_a_share_shorter_than_the_shortest_piece_joins_the_other_weeks() -> None:
    # A quarter hour this week of work done half an hour at a time, and 5 the next, as 6 to place: half an hour this
    # week leaves the next one short, so the two can't both be had.
    reading = work("a", 12, 24, min_chunk=2)
    assert shares_of([reading], {"a": {2: 1.0, 9: 5.0}}) == {"a": {1: 6}}
    assert shares_of([reading], {"a": {2: 2.0, 9: 5.0}}) == {"a": {0: 2, 1: 5}}
    assert shares_of([reading], {"a": {2: 1.0}}) == {"a": {0: 1}}  # on its own, a whole piece is placed for it


def test_what_waits_has_no_share_before_what_it_waits_for() -> None:
    first = work("first", 8, 24)
    then = work("then", 8, 24, depends_on=(DepSpec("first", 1.0, 0, 8, 0),))
    half = {2: 4.0, 9: 4.0}
    assert shares_of([then, first], {"first": half, "then": half}) == {"first": {0: 4, 1: 4}, "then": {1: 8}}
    # The first isn't done inside the plan's days, with all the time the two have there: nothing after it can start.
    assert shares_of([then, first], {"first": {9: 2.0}, "then": {9: 2.0}}) == {"first": {1: 4}}
    done = work("then", 8, 24, depends_on=(DepSpec("first", 1.0, 0, 8, 8),))  # what it waits for is done
    assert shares_of([done, first], {"first": half, "then": half})["then"] == {0: 4, 1: 4}


# What waits for work due after the plan's days (24 Dec, the audit: a 20-hour paper that waited for an hour's interview,
# both due weeks away, was given a share and the interview none: no plan could meet it, nothing at all was planned, and
# the plan read as late with nothing late)


def paper_after(*sources: EngineItem, **waits: int) -> EngineItem:
    """A 20 h paper due in the fourth week, waiting for all of each source."""
    needs = tuple(DepSpec(s.key, 1.0, 0, waits.get(s.key, s.need), 0) for s in sources)
    return work("paper", 80, 27, depends_on=needs)


SOME = {2: 12.0, 9: 12.0}  # the paper's allocated time inside the plan's two weeks, 3 h a week


def test_what_waits_gives_its_time_to_what_it_waits_for_first() -> None:
    """The two together have the time the forecast gave them: the source as soon as it can be done, then the paper."""
    interview = call()
    assert shares_of([paper_after(interview), interview], {"call": {2: 0.6, 9: 0.6}, "paper": SOME}) == {
        "call": {0: 4},
        "paper": {0: 9, 1: 12},
    }
    book = work("book", 20, 24, min_chunk=2)
    assert shares_of([paper_after(book), book], {"book": {2: 3.0, 9: 3.0}, "paper": SOME}) == {
        "book": {0: 15, 1: 5},
        "paper": {1: 10},
    }


def test_it_comes_in_the_first_week_with_time_for_it_and_what_waits_from_then() -> None:
    interview = call()  # nothing of either in the first week: it's full
    assert shares_of([paper_after(interview), interview], {"paper": {9: 24.0}}) == {"call": {1: 4}, "paper": {1: 20}}
    book = work("book", 20, 24, min_chunk=2)
    assert shares_of([paper_after(book), book], {"paper": {2: 6.0, 9: 18.0}}) == {
        "book": {0: 6, 1: 14},
        "paper": {1: 4},
    }


def test_what_waits_for_more_than_there_is_time_for_leaves_it_all_the_time() -> None:
    book = work("book", 100, 24, min_chunk=2)
    assert shares_of([paper_after(book), book], {"book": {2: 10.0, 9: 10.0}, "paper": SOME}) == {"book": {0: 22, 1: 22}}


def test_what_waits_for_something_that_cant_be_had_in_time_has_no_share() -> None:
    interview = work("call", 40, 24, shape="one_sitting")  # ten hours in one go, and a sliver of the forecast's time
    placed = {"call": {9: 1.0}, "paper": {9: 6.0}}
    assert shares_of([paper_after(interview), interview], placed) == {}


def test_a_chain_is_followed_to_its_start() -> None:
    first, then = call(), work("then", 4, 25, shape="one_sitting", depends_on=(DepSpec("call", 1.0, 0, 4, 0),))
    assert shares_of([paper_after(then), then, first], {"paper": SOME}) == {
        "call": {0: 4},
        "then": {0: 4},
        "paper": {0: 4, 1: 12},
    }
    assert shares_of([paper_after(then), then, first], {"paper": SOME, "then": {9: 4.0}}) == {
        "call": {0: 4},
        "then": {1: 4},
        "paper": {1: 20},
    }


def test_two_that_wait_for_one_thing_both_give_to_it() -> None:
    interview, talk = call(), work("talk", 40, 26, depends_on=(DepSpec("call", 1.0, 0, 4, 0),))
    placed = {"paper": {2: 3.0, 9: 12.0}, "talk": {2: 6.0, 9: 6.0}}
    got = shares_of([paper_after(interview), interview, talk], placed)
    assert got["call"] == {0: 4}
    assert sum(sum(weeks.values()) for weeks in got.values()) == 27


def test_work_the_plan_has_anyway_needs_no_share() -> None:
    soon, undated = work("soon", 4, 5), work("undated", 4)
    for source in (soon, undated):
        assert shares_of([paper_after(source), source], {"paper": SOME}) == {"paper": {0: 12, 1: 12}}


# What you put on the calendar yourself


def paper(**fields: object) -> Problem:
    """A 10 h paper due in four weeks, on a two-week plan."""
    return problem([item("assignment", 1, duration_units=40, due_utc=at(28, "17:00"), firmness="hard", **fields)],
                   slots=None, days=HORIZON)  # fmt: skip


def shared(p: Problem, need: int = 40, **shares: int) -> EngineItem:
    """The paper, `need` units of it left, after its shares: `first` and `second` week's units."""
    p.items["item:1"].need = need
    weeks = dict(zip(("first", "second"), sorted(p.grid.week_slots), strict=False))
    quotas = {weeks[k]: v for k, v in shares.items()}
    apply_quotas(p.items.values(), Allocation({}, {}, [], {"item:1": quotas} if quotas else {}, []),
                 p.grid.horizon_end, p.grid)  # fmt: skip
    return p.items["item:1"]


@pytest.mark.parametrize("how", ["locked", "preferred", "held"])
def test_work_you_put_on_the_calendar_keeps_its_time_with_no_share(how: str) -> None:
    # Dragged to a time, or its timer started, a paper due after the plan's days had no share and lost its block.
    p = paper()
    setattr(p.items["item:1"], how, frozenset(p.items["item:1"].allowed[4:12]))
    assert shared(p).need == 8
    assert shared(p).quotas == {}


def test_time_you_gave_it_counts_toward_that_weeks_share() -> None:
    p = paper()
    one = p.items["item:1"]
    one.preferred = frozenset(one.allowed[4:12])  # two hours, this week
    assert shared(p, first=4).need == 8  # longer than the share: all of the block
    assert shared(p, first=12).need == 12  # inside the share
    assert shared(p, first=4, second=6).need == 14  # and next week's on top, which can then still be met


def test_a_pin_and_the_shares_together_never_ask_for_more_than_is_left() -> None:
    p = paper()
    one = p.items["item:1"]
    one.preferred = frozenset(one.allowed[4:12])
    after = shared(p, need=10, first=2, second=6)
    assert after.need == 10
    assert sum(after.quotas.values()) <= 2 + 2  # 8 are on the calendar this week, so 2 are left for the next


def test_a_pin_where_it_may_not_go_asks_for_no_time_elsewhere() -> None:
    p = paper()
    one = p.items["item:1"]
    blocked = frozenset(s for s in range(p.grid.S) if s not in one.allowed_set)
    one.preferred = frozenset(sorted(blocked)[:8])
    assert shared(p).need == 0


def test_a_one_sitting_to_do_you_placed_stays_whole() -> None:
    p = paper(shape="one_sitting")
    one = p.items["item:1"]
    one.preferred = frozenset(one.allowed[4:8])  # half of it, as a shortened block
    after = shared(p, need=8)
    assert (after.need, after.quotas) == (8, {})


# What a weekly goal sets aside before other work is placed


def goal(key: str = "goal", target: int = 40, **fields: object) -> EngineItem:
    return EngineItem(key=key, amount="target", target=target, release_utc=NOW, due_utc=at(7, "04:00"), **fields)


def test_a_goal_sets_aside_only_what_is_left_of_it() -> None:
    days = make_days(7)
    whole = run([goal(), work("a", 1, 3)], days).claimed()
    half = run([goal(progress=20), work("a", 1, 3)], days).claimed()
    met = run([goal(progress=40), work("a", 1, 3)], days).claimed()
    over = run([goal(progress=60), work("a", 1, 3)], days).claimed()
    assert (sum(whole), sum(half), sum(met), sum(over)) == (40, 20, 0, 0)


@pytest.mark.parametrize("n, target", [(5, 4), (5, 3), (3, 10), (1, 3), (12, 1)])
def test_small_goals_set_aside_all_their_time_between_them(n: int, target: int) -> None:
    # Five goals of an hour a week each asked for a fraction of a quarter hour a day, each rounded to none: 0 h of 5.
    goals = [goal(f"g{k}", target) for k in range(n)]
    assert sum(run([*goals, work("a", 1, 3)], make_days(7)).claimed()) == n * target


def test_a_goal_made_partway_through_its_week_sets_aside_the_rest_of_it() -> None:
    thursday = at(3, "16:00")
    made = goal(target=56, began_utc=thursday)
    claimed = allocate(AllocatorInput(make_days(7), [made, work("a", 1, 3)], [], NOW, 7, at(7, "04:00"))).claimed()
    assert sum(claimed) == 28  # half the week is left, so half of it is asked for (engine/rules/measures.py)
