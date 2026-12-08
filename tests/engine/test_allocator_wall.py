"""The allocator stops work at its wall, as the scheduler does (8 Dec, the user: "do the cutoff"): work never planned
after its due (a hard window: pointless once late, an exam's prep) gets no day after it, and of the day the due falls
in only the part before it; what doesn't fit is overflow, counted as no room. Before, only a price kept it off the days
after its due, so an exam's prep that didn't fit was laid out after the exam: its finish read days after the exam and
the weeks after counted hours nobody would work.

Glass box: wall_of, part_before, the LP's days, Allocation.no_room. Black box: what a layout of days and work gets."""

from datetime import timedelta

import pytest

from friday.engine.allocator import AllocatorInput, AllocDay, day_capacities, part_before, wall_of
from friday.engine.problem import EngineItem
from friday.planner.even_cut import room_before
from tests.engine.helpers import MONDAY, at
from tests.engine.test_allocator import NOW, make_days, run, work

EIGHT = dict(free=10, cap=48)  # 0.8 × 10: 8 units a day


def prep(key: str, need: int, due: int, **fields: object) -> EngineItem:
    """Exam prep: soft, never planned after its due."""
    return EngineItem(key=key, need=need, due_utc=due, firmness="soft", window_is_hard=True, **fields)  # type: ignore[arg-type]


def after(units: list[float], day: int) -> float:
    return sum(u for d, u in enumerate(units) if d > day)


# glass box


def test_the_wall_is_the_due_of_work_never_planned_after_it_and_the_earlier_of_that_and_a_cutoff() -> None:
    assert wall_of(prep("p", 4, at(3, "09:00"))) == at(3, "09:00")
    assert wall_of(work("w", 4, 3)) is None  # late work still worth doing: a price, no wall
    assert wall_of(work("w", 4, 3, cutoff_utc=at(6, "00:00"))) == at(6, "00:00")  # late work's last chance
    assert wall_of(prep("p", 4, at(3, "09:00"), cutoff_utc=at(6, "00:00"))) == at(3, "09:00")
    assert wall_of(prep("p", 4, at(5, "09:00"), cutoff_utc=at(4, "00:00"))) == at(4, "00:00")
    assert wall_of(EngineItem(key="x", need=4, window_is_hard=True)) is None  # no due: nothing to stop at


def test_part_before_is_all_of_a_day_ending_by_the_wall_none_after_and_the_share_of_its_own() -> None:
    [monday, tuesday] = make_days(2)
    assert part_before(monday, at(1, "04:00")) == 1.0  # Monday's day ends as Tuesday's begins
    assert part_before(tuesday, at(1, "04:00")) == 0.0
    assert part_before(tuesday, at(1, "10:00")) == pytest.approx(6 / 24)  # an exam at 10am: 4am to 10am
    assert part_before(monday, at(9, "10:00")) == 1.0


def test_even_cut_counts_the_room_the_allocator_gives_walled_work() -> None:
    days = make_days(7, **EIGHT)
    caps = day_capacities(AllocatorInput(days, [], [], NOW, 14, at(14, "04:00")))
    due = at(3, "10:00")
    by_day = [cap * part_before(d, due) for d, cap in zip(days, caps, strict=True)]
    assert room_before(due, days, caps) == pytest.approx(sum(by_day))
    found = run([prep("p", 1000, due)], days)  # far more than fits: it takes all the room it has
    assert sum(found.units["p"]) == pytest.approx(room_before(due, days, caps))


def test_no_room_counts_whole_units_of_walled_work_short_of_room_inside_the_days_only() -> None:
    days = make_days(7, **EIGHT)
    found = run([prep("short", 40, at(2, "04:00")), prep("past", 400, at(30, "09:00"))], days)
    assert found.no_room == {"short": 24}  # 2 days × 8 of 40
    assert found.over["past"] > 0  # due past the days: what doesn't fit is past the forecast, not before its due
    late = run([work("hard", 99, 1)], days)
    assert late.over["hard"] > 0 and late.no_room == {}  # late work with no wall overflows the days: not no room
    nearly = run([prep("p", 16, at(2, "04:00")), prep("q", 1, at(2, "04:00"))], days)
    assert nearly.no_room == {"p": 1} or nearly.no_room == {"q": 1}  # a whole unit over, never a sliver


# black box


def test_work_pointless_once_late_gets_no_day_after_its_due() -> None:
    """The reproduction (8 Dec): 60 units of prep due on day 3, about 30 units of room before: 28 units went to days 4,
    5 and 11, the last of them a week after the exam."""
    found = run([prep("prep", 60, at(3, "23:00")), work("essay", 40, 10)], make_days(28, **EIGHT))
    assert after(found.units["prep"], 3) == pytest.approx(0)
    assert found.over["prep"] == pytest.approx(60 - 8 * 3 - 8 * 19 / 24)
    assert found.no_room == {"prep": 30}
    assert found.over["essay"] == pytest.approx(0)


def test_on_the_exams_own_day_only_the_part_before_it() -> None:
    found = run([prep("prep", 20, at(1, "10:00"))], make_days(7, **EIGHT))  # day 1 at 10am: 6 hours of its 24
    assert found.units["prep"][:3] == pytest.approx([8, 2, 0])
    assert found.over["prep"] == pytest.approx(10)


def test_hard_work_never_planned_after_its_due_is_walled_too() -> None:
    walled = EngineItem(key="paper", need=40, due_utc=at(2, "04:00"), firmness="hard", window_is_hard=True)
    found = run([walled], make_days(7, **EIGHT))
    assert after(found.units["paper"], 1) == pytest.approx(0) and found.no_room == {"paper": 24}


def test_late_work_still_worth_doing_is_planned_after_its_due_as_before() -> None:
    for firmness in ("hard", "soft"):
        found = run([work("hw", 40, 1, firmness=firmness)], make_days(7, **EIGHT))
        assert after(found.units["hw"], 1) == pytest.approx(24) and found.no_room == {}


def test_a_cutoff_alone_still_stops_late_work_and_its_day_gives_its_part() -> None:
    """A late-cutoff rule's day (planner/late_cutoff.py) at midnight: the 4am day before holds 20 of its hours."""
    found = run([work("hw", 99, 0, cutoff_utc=at(3, "00:00"))], make_days(7, **EIGHT))
    assert found.units["hw"][:4] == pytest.approx([8, 8, 8 * 20 / 24, 0])
    assert after(found.units["hw"], 2) == pytest.approx(0)


def test_the_day_after_an_exam_holds_none_of_its_prep_and_later_work_has_the_days_after() -> None:
    """The exam as day 2 begins: its prep had day 2 as well (a day late, priced); now only days 0 and 1."""
    days = make_days(10, **EIGHT)
    found = run([prep("prep", 80, at(2, "04:00")), work("essay", 56, 9, firmness="soft")], days)
    assert sum(found.units["prep"]) == pytest.approx(16)
    assert sum(found.units["essay"][2:]) == pytest.approx(56) and found.over["essay"] == pytest.approx(0)


def test_a_wall_before_the_first_day_leaves_no_days() -> None:
    days = [AllocDay(MONDAY + timedelta(days=d), at(d, "04:00"), at(d + 1, "04:00"), 10, 48, 0) for d in range(3)]
    found = run([prep("gone", 8, at(0, "04:00"))], days)
    assert found.units["gone"] == [0.0, 0.0, 0.0] and found.no_room == {"gone": 8}
