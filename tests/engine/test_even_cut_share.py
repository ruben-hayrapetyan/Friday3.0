"""The even cut's share, glass box (planner/even_cut.py): fill the free time before each exam, earliest first, after the
other work due by then; every exam's prep gets the same share, the largest that fits. Made-up days and work, so each
number can be worked out by hand; then random ones, where the share always fits and, below all of it, can't be any
bigger."""

import random
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from friday.engine.allocator import AllocatorInput, AllocDay, day_capacities
from friday.engine.problem import EngineItem
from friday.planner.even_cut import cut_evenly, hours_said, prep_said, room_before, rule_said, share_that_fits

DAY = 1440
UNITS = 15  # minutes a unit


def days(free_units: list[int]) -> list[AllocDay]:
    first = date(2026, 12, 1)
    return [
        AllocDay(first + timedelta(days=d), d * DAY, (d + 1) * DAY, free_units=f, cap_units=10_000, week=0)
        for d, f in enumerate(free_units)
    ]


def alloc(free_units: list[int], items: list[EngineItem]) -> AllocatorInput:
    return AllocatorInput(days(free_units), items, [], 0, 14, 14 * DAY, utilization=1.0)


def prep(key: str, need: int, due_day: float, **more: object) -> EngineItem:
    return EngineItem(key=f"item:{key}", preset="Exam prep", amount="fixed", need=need, due_utc=int(due_day * DAY),
                      window_is_hard=True, firmness="hard", **more)  # type: ignore[arg-type]  # fmt: skip


def work(key: str, need: int, due_day: float) -> EngineItem:
    return EngineItem(key=f"item:{key}", preset="Assignment", amount="fixed", need=need, due_utc=int(due_day * DAY),
                      firmness="hard")  # fmt: skip


def problem(*items: EngineItem) -> SimpleNamespace:
    return SimpleNamespace(items={i.key: i for i in items})


def caps(free: list[int]) -> list[int]:
    return day_capacities(alloc(free, []))


def test_room_before_a_due_counts_whole_days_and_the_part_of_its_own() -> None:
    free = [40, 40, 40]
    assert room_before(2 * DAY, days(free), caps(free)) == sum(caps(free)[:2])
    assert room_before(int(2.5 * DAY), days(free), caps(free)) == pytest.approx(sum(caps(free)[:2]) + caps(free)[2] / 2)


def test_all_of_it_fits_nothing_is_cut() -> None:
    items = [prep("a", 10, 2), prep("b", 10, 3)]
    assert share_that_fits(problem(*items), alloc([40, 40, 40], items)) == 1.0


def test_the_tightest_exam_sets_everyones_share() -> None:
    """Room 38 a day (95% of 40). By day 2: 76 for a's 100 (0.76); by day 3: 114 for 200 (0.57). The share is 0.57."""
    items = [prep("a", 100, 2), prep("b", 100, 3)]
    room = caps([40, 40, 40])
    assert share_that_fits(problem(*items), alloc([40, 40, 40], items)) == pytest.approx(sum(room) / 200)


def test_other_work_due_first_takes_its_time_first() -> None:
    items = [prep("a", 100, 2), work("essay", 30, 1)]
    room = caps([40, 40])
    assert share_that_fits(problem(*items), alloc([40, 40], items)) == pytest.approx((sum(room) - 30) / 100)


def test_other_work_due_after_an_exam_doesnt_take_its_time() -> None:
    items = [prep("a", 100, 2), work("essay", 30, 3)]
    room = caps([40, 40, 40])
    assert share_that_fits(problem(*items), alloc([40, 40, 40], items)) == pytest.approx(sum(room[:2]) / 100)


def test_an_exam_past_the_plan_counts_the_days_before_it() -> None:
    """A third exam on day 9, past a 7-day plan: its prep counts against the days the allocator sees up to it."""
    near = [prep("a", 100, 2), prep("b", 100, 3)]
    far = [*near, prep("c", 100, 9)]
    free = [40] * 10
    alone, with_far = (share_that_fits(problem(*i), alloc(free, i)) for i in (near, far))
    assert with_far <= alone  # it can only make the share smaller, never larger
    assert with_far == pytest.approx(min(alone, sum(caps(free)[:9]) / 300))


def test_cut_sets_each_preps_time_to_the_same_share_and_reports_it() -> None:
    items = [prep("1", 100, 2, min_chunk=8), prep("2", 40, 3)]
    settings = {"rules": [SimpleNamespace(type="even_cut", enabled=True)]}
    cut = cut_evenly(settings, problem(*items), alloc([20, 20, 20], items))
    assert cut is not None and 0 < cut.share < 1 and cut.preps == 2
    assert {k: v for k, v in cut.units.items()} == {
        "item:1": (100, int(100 * cut.share)),
        "item:2": (40, int(40 * cut.share)),
    }
    assert items[0].need == int(100 * cut.share) and items[0].min_chunk <= items[0].need
    said = cut.report()
    assert said["hours"]["1"] == [25.0, int(100 * cut.share) * UNITS / 60] and said["preps"] == 2


def test_switched_off_it_cuts_nothing() -> None:
    items = [prep("1", 100, 2)]
    settings = {"rules": [SimpleNamespace(type="even_cut", enabled=False)]}
    assert cut_evenly(settings, problem(*items), alloc([20, 20], items)) is None
    assert items[0].need == 100


def test_prep_that_may_go_late_or_is_done_isnt_cut() -> None:
    """Only prep that's pointless after its exam (a hard window) and has time left is the rule's."""
    loose = prep("loose", 100, 2)
    loose.window_is_hard = False
    done = prep("done", 0, 2)
    items = [prep("a", 100, 2), loose, done]
    settings = {"rules": [SimpleNamespace(type="even_cut", enabled=True)]}
    cut = cut_evenly(settings, problem(*items), alloc([20, 20], items))
    assert cut is not None and set(cut.units) == {"item:a"} and loose.need == 100


def test_its_words() -> None:
    assert hours_said(27.5) == "27 h 30 min" and hours_said(60) == "60 h" and hours_said(0.25) == "15 min"
    assert rule_said(None) == "Covers nothing in this plan"
    assert rule_said({"share": 1.0, "preps": 3, "hours": {}}) == "All exam prep fits: nothing cut"
    assert rule_said({"share": 0.493, "preps": 3, "hours": {}}) == "Every exam's prep cut to 49%"
    cut = {"share": 0.45, "preps": 2, "hours": {"7": [60.0, 27.0]}}
    assert prep_said(cut, 7) == "Cut to 27 h of 60 h: your rule cuts every exam's prep to 45%"
    assert prep_said(cut, 8) is None and prep_said(None, 7) is None


@pytest.mark.parametrize("seed", range(300))
def test_random_exams_get_a_share_that_fits_and_none_bigger_would(seed: int) -> None:
    rng = random.Random(seed)
    free = [rng.randint(0, 48) for _ in range(rng.randint(3, 20))]
    n = len(free)
    items = [prep(str(k), rng.randint(1, 120), rng.uniform(0.3, n + 3)) for k in range(rng.randint(1, 5))]
    items += [work(f"w{k}", rng.randint(1, 40), rng.uniform(0.3, n)) for k in range(rng.randint(0, 3))]
    share = share_that_fits(problem(*items), alloc(free, items))
    assert 0.0 <= share <= 1.0
    room = caps(free)
    preps = sorted((i for i in items if i.preset == "Exam prep"), key=lambda i: i.due_utc)
    tight = []
    for k, item in enumerate(preps):  # by each exam: its share of the prep due then fits in the room left
        others = sum(i.need for i in items if i.preset != "Exam prep" and i.due_utc <= item.due_utc)
        left = room_before(item.due_utc, days(free), room) - others
        needed = share * sum(p.need for p in preps[: k + 1])
        assert needed <= max(0.0, left) + 1e-9, (seed, k)
        tight.append(needed >= max(0.0, left) - 1e-6)
    assert share == 1.0 or any(tight), seed  # below all of it, some exam has no room for more
