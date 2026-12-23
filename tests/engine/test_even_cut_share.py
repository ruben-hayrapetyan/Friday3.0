"""The even cut's share, glass box (planner/even_cut.py): fill the free time before each exam, earliest first, after the
other work due by then; every exam's prep gets the same share, the largest that fits. Made-up days and work, so each
number can be worked out by hand; then random ones, where the share always fits and, below all of it, can't be any
bigger."""

import random
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from friday.core.time import GridSpec, make_grid
from friday.engine.allocator import AllocatorInput, AllocDay, day_capacities
from friday.engine.problem import EngineItem
from friday.planner.even_cut import (
    cut_evenly,
    hours_said,
    other_work_by,
    prep_said,
    preps,
    room_before,
    rule_said,
    share_that_fits,
    shares_that_fit,
)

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


def test_cut_sets_each_preps_time_to_its_share_and_reports_it() -> None:
    """Room 19 a day: 1's 100 by day 2 has 38 (0.38); 2's 40 by day 3 has the 19 after them (0.475): each its own."""
    items = [prep("1", 100, 2, min_chunk=8), prep("2", 40, 3)]
    settings = {"rules": [SimpleNamespace(type="even_cut", enabled=True)]}
    room = caps([20, 20, 20])
    cut = cut_evenly(settings, problem(*items), alloc([20, 20, 20], items))
    first, second = sum(room[:2]) / 100, (sum(room) - sum(room[:2])) / 40
    assert cut is not None and cut.share == pytest.approx(first) and cut.preps == 2
    assert cut.units == {"item:1": (100, int(100 * first)), "item:2": (40, int(40 * second))}
    assert items[0].need == int(100 * first) and items[0].min_chunk <= items[0].need
    said = cut.report()
    assert said["hours"]["1"] == [25.0, int(100 * first) * UNITS / 60] and said["preps"] == 2


def test_an_exam_hours_away_doesnt_cut_a_later_one_that_has_room() -> None:
    """13 Dec, the user: "why its not planning CS Final prep before the CS Final": the Math final that morning (0.6 h
    before it for 10.75 h of prep) cut every exam to 5.9%, the CS final three days on with 39 h free to 1.75 h."""
    items = [prep("math", 43, 0.05), prep("chem", 22, 0.5), prep("cs", 100, 3.5)]
    free = [40, 40, 40, 40]
    shares = shares_that_fit(problem(*items), alloc(free, items))
    room = caps(free)
    assert shares["item:math"] == pytest.approx(room[0] * 0.05 / 43)  # what fits before it
    assert shares["item:chem"] == pytest.approx(min(1.0, (room[0] * 0.5 - room[0] * 0.05) / 22))
    assert shares["item:cs"] == 1.0  # all of it: its days hold it
    assert share_that_fits(problem(*items), alloc(free, items)) == shares["item:math"]  # the smallest, as before


def test_an_exam_begun_takes_nothing_and_costs_the_others_nothing() -> None:
    items = [prep("1", 100, 0), prep("2", 50, 2)]  # 1's exam has begun
    shares = shares_that_fit(problem(*items), alloc([40, 40, 40], items))
    assert shares == {"item:1": 0.0, "item:2": 1.0}
    settings = {"rules": [SimpleNamespace(type="even_cut", enabled=True)]}
    cut = cut_evenly(settings, problem(*items), alloc([40, 40, 40], items))
    assert cut is not None and set(cut.units) == {"item:1"} and items[1].need == 50
    assert rule_said(cut.report()) == "One exam's prep cut to 1%: the rest fits"


@pytest.mark.parametrize("seed", range(40))
def test_on_random_exams_the_shares_are_as_even_as_the_days_allow(seed: int) -> None:
    """Max-min fair: later exams never get less; every exam's cut prep, with all due before it, fits before it; and
    where an exam is cut, some exam at or after it with its share is full to its free time (no share could grow
    without one no bigger shrinking)."""
    rng = random.Random(seed)
    free = [rng.choice((0, 10, 20, 40)) for _ in range(10)]
    items = [prep(str(n), rng.randint(1, 160), rng.uniform(0, 9)) for n in range(rng.randint(1, 5))]
    items += [work(f"w{n}", rng.randint(1, 40), rng.uniform(0, 9)) for n in range(rng.randint(0, 3))]
    made = problem(*items)
    alloc_ = alloc(free, items)
    shares = shares_that_fit(made, alloc_)
    found = preps(made)
    keys = {i.key for i in found}
    room = [room_before(i.due_utc, alloc_.days, caps(free)) - other_work_by(made, i.due_utc, keys) for i in found]
    ordered = [shares[i.key] for i in found]
    assert all(0 <= a <= b <= 1 for a, b in zip(ordered, ordered[1:], strict=False)) or len(ordered) <= 1
    taken = 0.0
    for k, item in enumerate(found):
        taken += item.need * shares[item.key]
        assert taken <= max(0.0, room[k]) + 1e-6 or shares[item.key] == 0, (seed, k)
    for k, item in enumerate(found):
        if shares[item.key] < 1:
            tight = [
                j
                for j in range(k, len(found))
                if shares[found[j].key] == shares[item.key]
                and sum(found[i].need * shares[found[i].key] for i in range(j + 1)) >= max(0.0, room[j]) - 1e-6
            ]
            assert tight, (seed, k, ordered)  # fmt: skip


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
    cut = {"share": 0.45, "preps": 2, "hours": {"7": [60.0, 27.0], "9": [20.0, 9.0]}}  # both cut alike: shared days
    assert prep_said(cut, 7) == "Cut to 27 h of 60 h: your rule cuts every exam's prep to 45%"
    assert rule_said(cut) == "Every exam's prep cut to 45%"
    assert prep_said(cut, 8) is None and prep_said(None, 7) is None
    uneven = {"share": 0.06, "preps": 3, "hours": {"7": [10.75, 0.63], "9": [5.5, 5.06]}}  # the third all fits
    assert prep_said(uneven, 9) == ("Cut to 5 h 4 min of 5 h 30 min (92%): your rule cuts exam prep to what fits "
                                    "before each exam, the same share where exams share their days")  # fmt: skip
    assert rule_said(uneven) == "Exam prep cut to what fits before each exam: 6% to 92%"
    assert (
        rule_said({"share": 0.0, "preps": 2, "hours": {"7": [10.0, 0.25]}})
        == "One exam's prep cut to 2%: the rest fits"
    )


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


ON = {"rules": [SimpleNamespace(type="even_cut", enabled=True)]}


def locked(one: EngineItem, units: int) -> EngineItem:
    one.locked = frozenset(range(units))
    one.allowed_set = frozenset(range(1000))
    return one


def with_grid(*items: EngineItem) -> SimpleNamespace:
    return SimpleNamespace(
        items={i.key: i for i in items}, grid=make_grid(0, GridSpec("UTC", horizon_days=14), 14 * DAY)
    )


def test_prep_you_locked_is_never_cut_below_that_and_the_others_share_whats_left() -> None:
    """23 Dec, the audit: 30 hours of prep of which 16 were locked was cut to 14, so the locks were broken up and said
    not to have been kept."""
    math, chem = locked(prep("math", 100, 5), 60), prep("chem", 100, 5)
    p, a = with_grid(math, chem), alloc([20] * 5, [math, chem])  # about 100 units free for 200 of prep
    found = cut_evenly(ON, p, a)
    assert found is not None and (math.need, chem.need) == (60, sum(caps([20] * 5)) - 60)


def test_a_lock_smaller_than_the_share_changes_nothing() -> None:
    math, chem = locked(prep("math", 100, 5), 20), prep("chem", 100, 5)
    cut_evenly(ON, with_grid(math, chem), alloc([20] * 5, [math, chem]))
    assert math.need == chem.need == sum(caps([20] * 5)) // 2


def test_locks_beyond_what_is_free_leave_the_others_nothing_but_a_quarter_hour() -> None:
    math, chem = locked(prep("math", 100, 5), 100), prep("chem", 100, 5)
    cut_evenly(ON, with_grid(math, chem), alloc([10] * 5, [math, chem]))
    assert (math.need, chem.need) == (100, 1)
